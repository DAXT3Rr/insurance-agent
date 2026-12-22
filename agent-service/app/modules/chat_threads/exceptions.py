from app.core.exceptions import ApplicationError

#继承自ApplicationError，表示当前对话不存在 或者 不属于当前用户，可以再main中统一捕获这个异常，返回json格式的错误信息
class ChatThreadNotFoundError(ApplicationError):
    """查找的对话不存在 或者 不属于当前用户"""
    status_code = 400
    code = "CHAT_THREAD_NOT_FOUND"
    message = "当前对话不存在 或者 不属于当前用户"
