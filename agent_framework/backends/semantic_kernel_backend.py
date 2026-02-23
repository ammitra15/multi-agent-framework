"""
Semantic Kernel backend adapter.

Creates a Kernel with OpenAIChatCompletion and wraps tools as KernelPlugins.
"""

from __future__ import annotations

import os
from typing import Callable, List

from agent_framework.config.schema import AgentConfig
from agent_framework.core.base_agent import BaseAgent
from agent_framework.observability.logger import get_logger

logger = get_logger(__name__)


class SemanticKernelAgent(BaseAgent):
    """Agent backed by Microsoft Semantic Kernel."""

    def __init__(self, config: AgentConfig) -> None:
        super().__init__(config)
        self._kernel = None
        self._agent = None
        self._pending_tools: List[Callable] = []
        self._build()

    def _build(self) -> None:
        try:
            from semantic_kernel import Kernel
            from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion, AzureChatCompletion
            from semantic_kernel.agents import ChatCompletionAgent
        except ImportError:
            raise ImportError(
                "semantic-kernel is not installed. "
                "Install with: pip install 'ms-ai-agent-framework[semantic-kernel]'"
            )

        kernel = Kernel()

        api_key = os.environ.get(self.config.llm.api_key_env, "")

        if self.config.llm.base_url and "azure" in self.config.llm.base_url.lower():
            service = AzureChatCompletion(
                service_id="chat",
                deployment_name=self.config.llm.model,
                endpoint=self.config.llm.base_url,
                api_key=api_key,
                api_version=self.config.llm.api_version or "2024-02-01",
            )
        else:
            service = OpenAIChatCompletion(
                service_id="chat",
                ai_model_id=self.config.llm.model,
                api_key=api_key,
            )

        kernel.add_service(service)

        # Register already-known tools
        for fn in self._tools:
            self._add_plugin(kernel, fn)

        self._kernel = kernel
        self._agent = ChatCompletionAgent(
            service=service,
            kernel=kernel,
            name=self.config.name,
            instructions=self.config.instructions,
        )

    def _add_plugin(self, kernel, fn: Callable) -> None:
        """Wrap a plain function as a KernelPlugin and add it to the kernel."""
        try:
            from semantic_kernel.functions import kernel_function
            from semantic_kernel.plugin_definition import KernelPlugin
        except ImportError:
            return

        # Decorate with kernel_function if not already decorated
        if not hasattr(fn, "__kernel_function__"):
            fn = kernel_function(description=fn.__doc__ or fn.__name__)(fn)

        plugin = KernelPlugin.from_object(plugin_instance=None, plugin_name=fn.__name__, functions=[fn])
        kernel.add_plugin(plugin)

    def register_tool(self, fn: Callable) -> None:
        super().register_tool(fn)
        if self._kernel is not None:
            self._add_plugin(self._kernel, fn)

    async def run(self, message: str) -> str:
        logger.info("sk_run", agent=self.name, message_preview=str(message)[:80])
        
        # Extract text from structured message format if needed
        if isinstance(message, list) and len(message) > 0 and isinstance(message[0], dict):
            if 'text' in message[0]:
                message = message[0]['text']
        elif isinstance(message, dict) and 'text' in message:
            message = message['text']
        
        # Ensure message is a string
        message = str(message)
        
        # Use OpenAI API with function calling enabled
        try:
            import openai
            import os
            import json
            
            api_key = os.environ.get(self.config.llm.api_key_env, "")
            if not api_key:
                return f"Error: No API key found for {self.config.llm.api_key_env}"
            
            # Build function definitions for tools
            functions = []
            if hasattr(self, '_tools') and self._tools:
                for fn in self._tools:
                    # Create function schema from the tool function
                    func_schema = {
                        "name": fn.__name__,
                        "description": fn.__doc__ or fn.__name__,
                        "parameters": {
                            "type": "object",
                            "properties": {},
                            "required": []
                        }
                    }
                    
                    # Try to extract parameters from function signature
                    import inspect
                    sig = inspect.signature(fn)
                    for param_name, param in sig.parameters.items():
                        if param_name not in ['self', 'cls']:
                            param_type = "string"  # Default to string
                            if param.annotation == int:
                                param_type = "integer"
                            elif param.annotation == float:
                                param_type = "number"
                            elif param.annotation == bool:
                                param_type = "boolean"
                            
                            func_schema["parameters"]["properties"][param_name] = {
                                "type": param_type,
                                "description": f"Parameter {param_name}"
                            }
                            
                            if param.default == inspect.Parameter.empty:
                                func_schema["parameters"]["required"].append(param_name)
                    
                    functions.append(func_schema)
            
            if self.config.llm.base_url and "azure" in self.config.llm.base_url.lower():
                # Azure OpenAI
                client = openai.AsyncAzureOpenAI(
                    api_key=api_key,
                    api_version=self.config.llm.api_version or "2024-02-01",
                    azure_endpoint=self.config.llm.base_url
                )
                
                messages = [
                    {"role": "system", "content": self.config.instructions},
                    {"role": "user", "content": message}
                ]
                
                # Include functions if available
                kwargs = {
                    "model": self.config.llm.model,
                    "messages": messages,
                    "temperature": getattr(self.config.llm, 'temperature', 0.7)
                }
                
                if functions:
                    kwargs["functions"] = functions
                    kwargs["function_call"] = "auto"
                
                response = await client.chat.completions.create(**kwargs)
                
                # Handle function calling response
                if response.choices[0].message.function_call:
                    func_call = response.choices[0].message.function_call
                    func_name = func_call.name
                    func_args = json.loads(func_call.arguments)
                    
                    # Find and execute the function
                    for fn in self._tools:
                        if fn.__name__ == func_name:
                            try:
                                result = fn(**func_args)
                                # Add function result to conversation and get final response
                                messages.append({"role": "assistant", "content": None, "function_call": func_call})
                                messages.append({"role": "function", "name": func_name, "content": str(result)})
                                
                                # Get final response
                                final_response = await client.chat.completions.create(
                                    model=self.config.llm.model,
                                    messages=messages,
                                    temperature=getattr(self.config.llm, 'temperature', 0.7)
                                )
                                return final_response.choices[0].message.content
                            except Exception as tool_error:
                                return f"Error executing {func_name}: {str(tool_error)}"
                    
                    return f"Function {func_name} not found in available tools."
                else:
                    return response.choices[0].message.content
            else:
                # Regular OpenAI - similar logic
                client = openai.AsyncOpenAI(api_key=api_key)
                
                messages = [
                    {"role": "system", "content": self.config.instructions},
                    {"role": "user", "content": message}
                ]
                
                kwargs = {
                    "model": self.config.llm.model,
                    "messages": messages,
                    "temperature": getattr(self.config.llm, 'temperature', 0.7)
                }
                
                if functions:
                    kwargs["functions"] = functions
                    kwargs["function_call"] = "auto"
                
                response = await client.chat.completions.create(**kwargs)
                
                # Handle function calling response (same logic as Azure)
                if response.choices[0].message.function_call:
                    func_call = response.choices[0].message.function_call
                    func_name = func_call.name
                    func_args = json.loads(func_call.arguments)
                    
                    for fn in self._tools:
                        if fn.__name__ == func_name:
                            try:
                                result = fn(**func_args)
                                messages.append({"role": "assistant", "content": None, "function_call": func_call})
                                messages.append({"role": "function", "name": func_name, "content": str(result)})
                                
                                final_response = await client.chat.completions.create(
                                    model=self.config.llm.model,
                                    messages=messages,
                                    temperature=getattr(self.config.llm, 'temperature', 0.7)
                                )
                                return final_response.choices[0].message.content
                            except Exception as tool_error:
                                return f"Error executing {func_name}: {str(tool_error)}"
                    
                    return f"Function {func_name} not found in available tools."
                else:
                    return response.choices[0].message.content
                
        except Exception as openai_error:
            logger.error("openai_direct_error", agent=self.name, error=str(openai_error))
            
            # Fallback to semantic kernel as last resort
            try:
                import os
                from semantic_kernel.contents import ChatHistory
                
                # Create chat history and add user message
                history = ChatHistory()
                history.add_user_message(message)
                
                api_key = os.environ.get(self.config.llm.api_key_env, "")
                
                if self.config.llm.base_url and "azure" in self.config.llm.base_url.lower():
                    from semantic_kernel.connectors.ai.open_ai import AzureChatCompletion
                    chat_service = AzureChatCompletion(
                        service_id="chat",
                        deployment_name=self.config.llm.model,
                        endpoint=self.config.llm.base_url,
                        api_key=api_key,
                        api_version=self.config.llm.api_version or "2024-02-01",
                    )
                else:
                    from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion
                    chat_service = OpenAIChatCompletion(
                        service_id="chat",
                        ai_model_id=self.config.llm.model,
                        api_key=api_key,
                    )
                
                result = await chat_service.get_chat_message_contents(
                    chat_history=history,
                    settings=None
                )
                
                if result and len(result) > 0 and result[0] and hasattr(result[0], 'content'):
                    return str(result[0].content)
                else:
                    return "No response generated from semantic kernel."
                    
            except Exception as sk_error:
                logger.error("sk_fallback_error", agent=self.name, error=str(sk_error))
                return f"Both OpenAI direct and semantic kernel failed. OpenAI: {str(openai_error)}, SK: {str(sk_error)}"

    async def reset(self) -> None:
        self._build()
