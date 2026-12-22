"""remove guidance (言行对照) + chat history summary

用户 2026-12-08：
- 删除言行对照：drop guidance_checks；删掉 mdna_items 里 kind = target 的条目和 review_guidance 任务记录。
- 聊天只带最近几轮 + 较早内容的摘要：chat_sessions 加 history_summary / history_summary_upto。

Revision ID: a7c3e91d4b20
Revises: 302583e9cd3e
Create Date: 2026-12-08 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7c3e91d4b20'
down_revision: Union[str, Sequence[str], None] = '302583e9cd3e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('guidance_checks', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_guidance_checks_company_id'))
    op.drop_table('guidance_checks')
    op.execute("DELETE FROM mdna_items WHERE kind = 'target'")
    op.execute("DELETE FROM extraction_jobs WHERE task = 'review_guidance'")
    with op.batch_alter_table('chat_sessions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('history_summary', sa.Text(), nullable=True,
                                      comment='较早轮次的滚动摘要（发给 LLM 的上下文，不显示；用户 2026-12-08）'))
        batch_op.add_column(sa.Column('history_summary_upto', sa.Integer(), nullable=True,
                                      comment='摘要覆盖到的最后一条 chat_messages.id（含）'))


def downgrade() -> None:
    with op.batch_alter_table('chat_sessions', schema=None) as batch_op:
        batch_op.drop_column('history_summary_upto')
        batch_op.drop_column('history_summary')
    op.create_table('guidance_checks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('result_filing_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False, comment='met / missed / partial / unclear'),
    sa.Column('method', sa.String(length=16), nullable=False, comment='xbrl_rule / llm_text'),
    sa.Column('data', sa.JSON(), nullable=False, comment='说明、用到的指标值或 citations'),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_guidance_checks_company_id_companies')),
    sa.ForeignKeyConstraint(['result_filing_id'], ['filings.id'], name=op.f('fk_guidance_checks_result_filing_id_filings')),
    sa.ForeignKeyConstraint(['target_id'], ['mdna_items.id'], name=op.f('fk_guidance_checks_target_id_mdna_items')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_guidance_checks')),
    sa.UniqueConstraint('target_id', 'result_filing_id', name=op.f('uq_guidance_checks_target_id_result_filing_id'))
    )
    with op.batch_alter_table('guidance_checks', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_guidance_checks_company_id'), ['company_id'], unique=False)
