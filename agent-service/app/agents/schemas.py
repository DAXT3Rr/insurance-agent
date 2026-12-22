from typing import Literal

from langgraph.graph import MessagesState
from pydantic import BaseModel, Field
#意图识别种类
Intent = Literal[
    #闲聊
    "chitchat",
    #推荐
    "recommendation_plan",
    #理赔
    "claim",
    #转人工
    "human_handoff",
    #补充信息
    "fallback",
]
#真实意图状态（状态langraph里的流通的数据）可能还有
# 危险性判断、置信度等等，这里只需要意图以及理由（方便后期调试）
class RouteResult(BaseModel):
    """意图识别结果"""
    intent: Intent = Field(description="本轮消息应该进入的工作流")
    reason: str = Field(description="判断该意图的理由")

#除了本轮的意图还需要上一轮的意图，
# 因为假如agent问：你是否确认推荐？
# 用户回答：确认
# 单凭确认不能识别出具体意图
#继承MessagesState，里面有messages
#**LangGraph（不是 LangChain）的 Checkpointer 机制在负责；只要编译 graph 时传入了 checkpointer，
# 并且调用时指定同一个 `thread_id`，那么 `MessagesState` 里的消息、
# 以及你自定义的工作流字段，都会在每轮执行中自动更新并写入 checkpoint。**
#`MessagesState` 是 LangGraph 内置的对话专用状态类型，
#      核心作用是**帮你统一管理对话消息列表，并且默认采用「追加模式」**，不用自己手动维护消息合并。
#       Checkpoint 机制保存的就是**当前 Graph State 的完整快照**；
#       `MessagesState` 是你这个图的 State 类型，它里面的所有字段
#      （包括内置的 `messages`，以及你自定义的 `previous_workflow`、`active_workflow`）
#       都会被序列化后写入 checkpoint。

#`MessagesState` 是 LangGraph 内置的、专门为对话 Agent 设计的预置状态类，本质上是一个自带 `messages` 字段的 schema。
#它的核心价值：
#1. 内置 `messages: list[BaseMessage]` 字段，天然承载对话历史
#2. **自带追加合并逻辑（add_messages reducer）**：节点返回的新消息会自动追加到列表末尾，而不是整体覆盖，不用自己写合并逻辑
#3. 兼容 LangChain 全部消息类型（HumanMessage、AIMessage、ToolMessage 等）和工具调用流程
#4. 支持完整序列化，天然适配 Checkpoint 持久化
class InsuranceAgentState(MessagesState):
    """保险顾问主graph状态"""
    previous_workflow: Intent
    active_workflow: Intent
    last_business_workflow: Intent | None
