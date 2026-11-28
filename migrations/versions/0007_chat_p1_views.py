# pyright: reportAttributeAccessIssue=false
# (alembic_utils adds op.create_entity / op.drop_entity / op.replace_entity at runtime.)
"""Add P1 chat_api views (sessions, scores, exemptions) and extend terms/students views.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-28

Extends chat_api.terms (+grades_due_on, +closed_at) and chat_api.students (+inclusion_support),
and creates chat_api.sessions, chat_api.scores and chat_api.exemptions for term-close readiness,
Student 360° live formative tracking, daily unmarked-attendance checks and inclusion compliance.
"""

from collections.abc import Sequence

from alembic import op
from alembic_utils.pg_view import PGView

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

chat_api_terms_old = PGView(
    schema="chat_api",
    signature="terms",
    definition=r"""SELECT t.id,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    t.stage,
    t.sequence,
    t.name,
    t.short_name,
    t.starts_on,
    t.ends_on,
    t.status,
    (now() AT TIME ZONE tn.timezone)::date >= t.starts_on AND (now() AT TIME ZONE tn.timezone)::date <= t.ends_on AS is_current,
    (EXISTS ( SELECT 1
           FROM competency_term_levels l
          WHERE l.term_id = t.id AND l.superseded_at IS NULL AND l.deleted_at IS NULL)) AS has_levels
   FROM terms t
     JOIN academic_years ay ON ay.id = t.academic_year_id
     CROSS JOIN school tn
  WHERE t.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_terms_new = PGView(
    schema="chat_api",
    signature="terms",
    definition=r"""SELECT t.id,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    t.stage,
    t.sequence,
    t.name,
    t.short_name,
    t.starts_on,
    t.ends_on,
    t.status,
    (now() AT TIME ZONE tn.timezone)::date >= t.starts_on AND (now() AT TIME ZONE tn.timezone)::date <= t.ends_on AS is_current,
    (EXISTS ( SELECT 1
           FROM competency_term_levels l
          WHERE l.term_id = t.id AND l.superseded_at IS NULL AND l.deleted_at IS NULL)) AS has_levels,
    t.grades_due_on,
    t.closed_at
   FROM terms t
     JOIN academic_years ay ON ay.id = t.academic_year_id
     CROSS JOIN school tn
  WHERE t.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_students_old = PGView(
    schema="chat_api",
    signature="students",
    definition=r"""SELECT st.id AS student_id,
    st.given_name,
    st.preferred_name,
    st.paternal_surname,
    st.maternal_surname,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    g.label AS grade,
    g.long_label AS grade_long,
    g.ordinal AS grade_ordinal,
    g.stage,
    s.id AS section_id,
    s.label AS section,
    s.name AS section_name,
    sm.joined_on,
    sm.left_on,
    sm.status AS membership_status
   FROM section_memberships sm
     JOIN students st ON st.id = sm.student_id
     JOIN sections s ON s.id = sm.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = sm.academic_year_id
  WHERE sm.deleted_at IS NULL AND st.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_students_new = PGView(
    schema="chat_api",
    signature="students",
    definition=r"""SELECT st.id AS student_id,
    st.given_name,
    st.preferred_name,
    st.paternal_surname,
    st.maternal_surname,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    g.label AS grade,
    g.long_label AS grade_long,
    g.ordinal AS grade_ordinal,
    g.stage,
    s.id AS section_id,
    s.label AS section,
    s.name AS section_name,
    sm.joined_on,
    sm.left_on,
    sm.status AS membership_status,
    st.inclusion_support
   FROM section_memberships sm
     JOIN students st ON st.id = sm.student_id
     JOIN sections s ON s.id = sm.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = sm.academic_year_id
  WHERE sm.deleted_at IS NULL AND st.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_sessions = PGView(
    schema="chat_api",
    signature="sessions",
    definition=r"""SELECT cs.id AS session_id,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    t.id AS term_id,
    t.sequence AS term_sequence,
    t.name AS term_name,
    t.short_name AS term_short_name,
    g.label AS grade,
    g.long_label AS grade_long,
    g.ordinal AS grade_ordinal,
    g.stage,
    s.id AS section_id,
    s.label AS section,
    s.name AS section_name,
    cl.id AS class_id,
    su.code AS subject_code,
    su.name AS subject_name,
    su.sort_order AS subject_order,
    titular.teacher_id,
    titular.display_name AS teacher,
    cs.session_date,
    cs.scheduled_start_at,
    cs.scheduled_end_at,
    cs.actual_start_at,
    cs.actual_end_at,
    cs.status,
    cs.topic,
    cs.attendance_taken_at,
    COALESCE(ar.records_count, 0) AS records_count,
    COALESCE(ar.bulk_records_count, 0) AS bulk_records_count,
    COALESCE(ar.absent_count, 0) AS absent_count,
    COALESCE(ar.late_count, 0) AS late_count
   FROM class_sessions cs
     JOIN classes cl ON cl.id = cs.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = cs.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     LEFT JOIN terms t ON t.id = cs.term_id AND t.deleted_at IS NULL
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT te.id AS teacher_id,
            te.display_name
           FROM class_teachers ct
             JOIN teachers te ON te.id = ct.teacher_id
          WHERE ct.class_id = cl.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND te.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date)
          ORDER BY ct.starts_on DESC
         LIMIT 1) titular ON true
     LEFT JOIN LATERAL ( SELECT count(*)::integer AS records_count,
            count(*) FILTER (WHERE ar_1.source = 'bulk'::text)::integer AS bulk_records_count,
            count(*) FILTER (WHERE ar_1.status = 'absent'::text)::integer AS absent_count,
            count(*) FILTER (WHERE ar_1.status = 'late'::text)::integer AS late_count
           FROM attendance_records ar_1
          WHERE ar_1.session_id = cs.id AND ar_1.deleted_at IS NULL) ar ON true
  WHERE cs.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL""",
)

chat_api_scores = PGView(
    schema="chat_api",
    signature="scores",
    definition=r"""SELECT sc.id AS score_id,
    a.id AS assessment_id,
    a.title AS assessment_title,
    a.kind AS assessment_kind,
    a.value_scale,
    a.due_at,
    st.id AS student_id,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    t.id AS term_id,
    t.sequence AS term_sequence,
    t.name AS term_name,
    t.short_name AS term_short_name,
    g.label AS grade,
    g.long_label AS grade_long,
    g.ordinal AS grade_ordinal,
    g.stage,
    s.id AS section_id,
    s.label AS section,
    s.name AS section_name,
    cl.id AS class_id,
    su.code AS subject_code,
    su.name AS subject_name,
    su.sort_order AS subject_order,
    titular.display_name AS teacher,
    sc.status,
    sc.raw_value,
    sc.max_value,
    gsl.code AS scale_level,
    sc.feedback,
    sc.recorded_at
   FROM scores sc
     JOIN assessments a ON a.id = sc.assessment_id
     JOIN students st ON st.id = sc.student_id
     JOIN classes cl ON cl.id = sc.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = s.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     LEFT JOIN terms t ON t.id = sc.term_id AND t.deleted_at IS NULL
     LEFT JOIN grade_scale_levels gsl ON gsl.id = sc.scale_level_id AND gsl.deleted_at IS NULL
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT te.display_name
           FROM class_teachers ct
             JOIN teachers te ON te.id = ct.teacher_id
          WHERE ct.class_id = cl.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND te.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date)
          ORDER BY ct.starts_on DESC
         LIMIT 1) titular ON true
  WHERE sc.superseded_at IS NULL AND sc.deleted_at IS NULL AND a.deleted_at IS NULL AND (a.status = ANY (ARRAY['published'::text, 'closed'::text])) AND st.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL""",
)

chat_api_exemptions = PGView(
    schema="chat_api",
    signature="exemptions",
    definition=r"""SELECT ce.id AS exemption_id,
    st.id AS student_id,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    ay.year AS academic_year,
    ay.status AS academic_year_status,
    su.code AS subject_code,
    su.name AS subject_name,
    su.sort_order AS subject_order,
    c.code AS competency_code,
    c.name AS competency_name,
    ce.reason,
    ce.document_ref,
    ce.authorized_at
   FROM competency_exemptions ce
     JOIN students st ON st.id = ce.student_id
     JOIN competencies c ON c.id = ce.competency_id
     JOIN subjects su ON su.id = c.subject_id
     JOIN academic_years ay ON ay.id = ce.academic_year_id
  WHERE ce.deleted_at IS NULL AND st.deleted_at IS NULL AND c.deleted_at IS NULL AND su.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)


def upgrade() -> None:
    op.execute("GRANT SELECT ON TABLE public.competency_exemptions TO mawta_chat_api")
    op.replace_entity(chat_api_terms_new)
    op.replace_entity(chat_api_students_new)
    op.create_entity(chat_api_sessions)
    op.create_entity(chat_api_scores)
    op.create_entity(chat_api_exemptions)
    for view in ("terms", "students", "sessions", "scores", "exemptions"):
        op.execute(f"ALTER VIEW chat_api.{view} OWNER TO mawta_chat_api")
        op.execute(f"GRANT SELECT ON chat_api.{view} TO mawta_chat")
    op.execute(
        "COMMENT ON VIEW chat_api.sessions IS "
        "'Active class sessions with attendance completion and bulk-entry indicators.'"
    )
    op.execute(
        "COMMENT ON VIEW chat_api.scores IS "
        "'Live formative assessment scores per student for mid-term 360 views.'"
    )
    op.execute(
        "COMMENT ON VIEW chat_api.exemptions IS "
        "'Active UGEL-authorized competency exemptions per student and academic year.'"
    )


def downgrade() -> None:
    op.drop_entity(chat_api_exemptions)
    op.drop_entity(chat_api_scores)
    op.drop_entity(chat_api_sessions)
    op.drop_entity(chat_api_students_new)
    op.create_entity(chat_api_students_old)
    op.drop_entity(chat_api_terms_new)
    op.create_entity(chat_api_terms_old)
    for view in ("terms", "students"):
        op.execute(f"ALTER VIEW chat_api.{view} OWNER TO mawta_chat_api")
        op.execute(f"GRANT SELECT ON chat_api.{view} TO mawta_chat")
    op.execute("REVOKE SELECT ON TABLE public.competency_exemptions FROM mawta_chat_api")
