from langchain.agents import *
from langchain.chat_models import init_chat_model
from langchain.tools import *
from dotenv import load_dotenv
import os

from langchain_openai import ChatOpenAI

load_dotenv()

@tool
def get_weather(city: str) -> str:
    """Get the current weather for a given city."""
    # This is a placeholder implementation. In a real scenario, you would call a weather API.
    return f"The current weather in {city} is sunny with a temperature of 25°C."

@tool
def square_number(number: int) -> str:
    """Return the square of a given number."""
    return f"The square of {number} is {number ** 2}."
model = init_chat_model(
    api_key=os.getenv("DASHSCOPE_API_KEY"),
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    model="deepseek-v4.1-flash-1017",
)
agent=create_agent(
    model=model,
    tools=[get_weather, square_number], 
    )

response=agent.invoke({"messages":[{"role":"user","content":"请帮我查询北京的天气，并计算数字5的平方。"}]})
print(response["messages"][-1].content)