# app/db/repositories/report_repo.py
"""
report_repo - chat_reports 表的数据访问层。
"""
import uuid
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.models import ChatReport


class ReportRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        session_id: str,
        report_content: str,
        facts_json: dict,
        start_time: datetime,
        end_time: datetime,
    ) -> ChatReport:
        """创建一份新的医疗档案"""
        report = ChatReport(
            session_id=session_id,
            report_content=report_content,
            facts_json=facts_json,
            start_time=start_time,
            end_time=end_time,
        )
        self.db.add(report)
        self.db.flush()
        return report

    def list_by_session(self, session_id: str) -> list[ChatReport]:
        """获取某会话的所有医疗档案（按时间倒序）"""
        stmt = (
            select(ChatReport)
            .where(ChatReport.session_id == session_id)
            .order_by(ChatReport.created_time.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    def get_latest_report(self, session_id: str) -> ChatReport | None:
        """获取该会话最新的一份档案"""
        stmt = (
            select(ChatReport)
            .where(ChatReport.session_id == session_id)
            .order_by(ChatReport.created_time.desc())
            .limit(1)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def delete_by_session(self, session_id: str) -> int:
        """删除某会话下所有的报告记录"""
        from sqlalchemy import delete
        stmt = delete(ChatReport).where(ChatReport.session_id == session_id)
        result = self.db.execute(stmt)
        return result.rowcount