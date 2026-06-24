"""通用响应包装与分页模型。

统一接口响应结构：{ code, message, data }，
并提供 success / error 工厂函数与分页响应模型。
"""
from typing import Any, Generic, List, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ResponseWrapper(BaseModel, Generic[T]):
    """统一响应包装结构。"""

    code: int = Field(default=0, description="业务状态码，0 表示成功")
    message: str = Field(default="ok", description="提示信息")
    data: Optional[T] = Field(default=None, description="业务数据")


class PageData(BaseModel, Generic[T]):
    """分页数据结构。"""

    items: List[T] = Field(default_factory=list, description="当前页数据列表")
    total: int = Field(default=0, description="总记录数")
    page: int = Field(default=1, description="当前页码")
    size: int = Field(default=20, description="每页大小")


def success(data: Any = None, message: str = "ok") -> dict:
    """构造成功响应字典。"""
    return {"code": 0, "message": message, "data": data}


def error(message: str = "error", code: int = 500, data: Any = None) -> dict:
    """构造错误响应字典。"""
    return {"code": code, "message": message, "data": data}
