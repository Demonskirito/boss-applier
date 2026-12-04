"""数据模型：用 Pydantic 把画像和岗位结构化，跑错格式能立刻报错。"""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field


class Filters(BaseModel):
    salary_min: int = 0
    skip_headhunter: bool = True
    skip_inactive_hr_days: int = 0
    exclude_keywords: List[str] = Field(default_factory=list)
    blacklist_companies: List[str] = Field(default_factory=list)


class Profile(BaseModel):
    """求职画像，由 profile.yaml 加载。"""

    name: str = "求职者"
    years_experience: int = 0
    summary: str = ""
    skills: List[str] = Field(default_factory=list)
    search_queries: List[str] = Field(default_factory=list)
    city_code: str = "100010000"
    filters: Filters = Field(default_factory=Filters)
    greeting_template: str = "你好$name，我对$company的$title岗位很感兴趣，方便聊聊吗？"
    use_llm: bool = False

    @property
    def skills_text(self) -> str:
        return "、".join(self.skills) if self.skills else "相关技能"


class Job(BaseModel):
    """一个岗位的结构化信息。"""

    job_id: str = ""
    title: str = ""
    company: str = ""
    salary: str = ""
    location: str = ""
    hr_name: str = ""
    hr_active: str = ""
    url: str = ""
    description: str = ""
    query: str = ""  # 由哪个关键词搜到的，便于统计

    @property
    def key(self) -> str:
        """去重键：优先用 公司+岗位名。

        之前用 job_id，结果同一家公司同一个岗位挂了两个 HR（job_id 不同）
        会被投两次，同一家公司收到两条一样的话很尴尬。
        """
        if self.company and self.title:
            return f"{self.company}::{self.title}"
        return self.job_id or f"{self.company}::{self.title}"


class ApplyOutcome(BaseModel):
    """一次投递的结果，用于统计和通知。"""

    job: Job
    status: str  # applied / skipped / failed
    reason: str = ""
