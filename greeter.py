"""打招呼语生成：默认用模板变量替换；开启 LLM 时按 JD 生成更自然的版本。"""

from __future__ import annotations

from models import Job, Profile


def render_template(job: Job, profile: Profile) -> str:
    """把模板里的 $变量 替换成实际内容。模板留空则返回空串（表示不发第二条）。"""
    text = (profile.greeting_template or "").strip()
    if not text:
        return ""
    mapping = {
        "$myname": profile.name or "我",
        "$company": job.company or "贵公司",
        "$title": job.title or "该岗位",
        "$name": job.hr_name or "你好",
        "$years": str(profile.years_experience),
        "$skills": profile.skills_text,
        "$summary": profile.summary,
    }
    # $myname 先替换，避免被 $name 误伤（实际不会命中，但顺序更稳）
    for key in ("$myname", "$company", "$title", "$name", "$years", "$skills", "$summary"):
        text = text.replace(key, mapping[key])
    # HR 名字为空时避免出现"你好你好"
    text = text.replace("你好你好", "你好")
    return text.strip()


def generate_greeting(job: Job, profile: Profile, settings) -> str:
    """生成招呼语：按画像开关决定走模板还是 LLM。"""
    if not profile.use_llm:
        return render_template(job, profile)

    if not settings.openai_api_key:
        print("[greeter] 未配置 OPENAI_API_KEY，回退到模板招呼语。")
        return render_template(job, profile)

    try:
        from openai import OpenAI

        client = OpenAI(
            base_url=settings.openai_base_url, api_key=settings.openai_api_key
        )
        prompt = (
            "你是求职者，请针对下面的岗位写一句给 HR 的打招呼语，"
            "要求：80字以内、中文、自然礼貌、突出匹配点、不要编造经历。\n\n"
            f"我的背景：{profile.summary}\n"
            f"我的技能：{profile.skills_text}\n"
            f"工作年限：{profile.years_experience} 年\n"
            f"岗位名称：{job.title}\n"
            f"公司：{job.company}\n"
            f"岗位描述：{job.description[:1200]}\n"
        )
        resp = client.chat.completions.create(
            model=settings.openai_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.7,
        )
        content = (resp.choices[0].message.content or "").strip()
        return content or render_template(job, profile)
    except Exception as e:
        print(f"[greeter] LLM 生成失败（{e}），回退到模板招呼语。")
        return render_template(job, profile)
