"""
DER tables (database nibl_der). Text data lives here; files (uploads, reports, norms) in applications/DER/data.

workers            contract / casual workers (no ERP code) incl. Aadhaar
nav_employees      company employees seen in NAV DPRs (deleted=True: never added back automatically)
list_values        dropdown lists: departments, contractors
change_log         every change in the worker master / lists (HR daily mail reads it)
uploads            every DPR + stop code upload, with the Employee ID changes made on screen
approvals          reports waiting for approval / sent
operator_history   daily operator productivity (REPEAT flag: below 85% on 3 report days)
settings_kv        recipients and other settings changed on screen
"""
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Worker(Base):
    __tablename__ = "workers"
    worker_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False, default="Contract")
    contractor: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    section: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    mobile: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    aadhaar: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    remark: Mapped[str] = mapped_column(Text, nullable=False, default="")
    added_by: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    added_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NavEmployee(Base):
    __tablename__ = "nav_employees"
    emp_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    section: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_on: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ListValue(Base):
    __tablename__ = "list_values"
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)       # departments | contractors
    value: Mapped[str] = mapped_column(String(80), primary_key=True)


class ChangeLog(Base):
    __tablename__ = "change_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    who: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    area: Mapped[str] = mapped_column(String(60), nullable=False)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    rec_id: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    by_email: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    by_name: Mapped[str] = mapped_column(String(150), nullable=False, default="")
    report_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    folder: Mapped[str] = mapped_column(Text, nullable=False)                # under data/uploads
    dpr_file: Mapped[str] = mapped_column(Text, nullable=False)
    stop_file: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")     # open | submitted
    edits: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)            # row -> [emp_id, emp_name]
    undo: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Approval(Base):
    __tablename__ = "approvals"
    ref: Mapped[str] = mapped_column(String(40), primary_key=True)
    kind: Mapped[str] = mapped_column(String(5), nullable=False)                     # R1 | R2
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    html_path: Mapped[str] = mapped_column(Text, nullable=False)
    xlsx_path: Mapped[str] = mapped_column(Text, nullable=False)
    to_list: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    cc_list: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending | sent | replaced
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    requested_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    decided_by: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_via: Mapped[str] = mapped_column(String(20), nullable=False, default="")    # mail | button
    upload_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")   # why "data issue" / "formatting issue"
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class OperatorHistory(Base):
    __tablename__ = "operator_history"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    emp_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    earned_h: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    count_h: Mapped[float] = mapped_column(Float, nullable=False, default=0)


class SettingKV(Base):
    __tablename__ = "settings_kv"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | None] = mapped_column(JSON, nullable=True)
