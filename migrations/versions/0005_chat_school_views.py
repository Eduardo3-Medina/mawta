# pyright: reportAttributeAccessIssue=false
# (alembic_utils adds op.create_entity / op.drop_entity at runtime, so pyright cannot see them.)
"""Add chat_api views for planning, assessments, conclusions and attendance.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-28

Exposes four read-only views in chat_api (owned by mawta_chat_api, granted SELECT to mawta_chat)
so the director chat can answer questions about lesson planning, assessment coverage, descriptive
conclusions and attendance without reading public tables directly.
"""

from collections.abc import Sequence

from alembic import op
from alembic_utils.pg_view import PGView

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

chat_api_planning = PGView(
    schema="chat_api",
    signature="planning",
    definition=r"""SELECT le.id AS experience_id,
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
    le.title,
    le.status,
    le.starts_on,
    le.ends_on,
    ( SELECT count(*)::integer AS count
           FROM experience_competencies ec
          WHERE ec.experience_id = le.id AND ec.deleted_at IS NULL) AS competencies_count,
    ( SELECT count(*)::integer AS count
           FROM planned_evidences pe
          WHERE pe.experience_id = le.id AND pe.deleted_at IS NULL) AS planned_evidences_count,
    ( SELECT count(*)::integer AS count
           FROM planned_evidences pe
          WHERE pe.experience_id = le.id AND pe.deleted_at IS NULL AND pe.accepted_at IS NULL) AS pending_evidences_count
   FROM learning_experiences le
     JOIN classes cl ON cl.id = le.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = le.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     JOIN terms t ON t.id = le.term_id
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT te.display_name
           FROM class_teachers ct
             JOIN teachers te ON te.id = ct.teacher_id
          WHERE ct.class_id = cl.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND te.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date)
          ORDER BY ct.starts_on DESC
         LIMIT 1) titular ON true
  WHERE le.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL AND t.deleted_at IS NULL""",
)

chat_api_assessments = PGView(
    schema="chat_api",
    signature="assessments",
    definition=r"""SELECT a.id AS assessment_id,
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
    a.title,
    a.kind,
    a.value_scale,
    a.status,
    a.due_at,
    a.student_id IS NOT NULL AS is_individual,
    COALESCE(sc.scores_count, 0) AS scores_count,
    COALESCE(sc.graded_count, 0) AS graded_count,
    COALESCE(sc.not_submitted_count, 0) AS not_submitted_count,
    COALESCE(sc.absent_count, 0) AS absent_count
   FROM assessments a
     JOIN classes cl ON cl.id = a.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = s.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     LEFT JOIN terms t ON t.id = a.term_id AND t.deleted_at IS NULL
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT te.display_name
           FROM class_teachers ct
             JOIN teachers te ON te.id = ct.teacher_id
          WHERE ct.class_id = cl.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND te.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date)
          ORDER BY ct.starts_on DESC
         LIMIT 1) titular ON true
     LEFT JOIN LATERAL ( SELECT count(*)::integer AS scores_count,
            count(*) FILTER (WHERE sc_1.status = 'graded'::text)::integer AS graded_count,
            count(*) FILTER (WHERE sc_1.status = 'not_submitted'::text)::integer AS not_submitted_count,
            count(*) FILTER (WHERE sc_1.status = 'absent'::text)::integer AS absent_count
           FROM scores sc_1
          WHERE sc_1.assessment_id = a.id AND sc_1.superseded_at IS NULL AND sc_1.deleted_at IS NULL) sc ON true
  WHERE a.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL""",
)

chat_api_conclusions = PGView(
    schema="chat_api",
    signature="conclusions",
    definition=r"""SELECT dc.id AS conclusion_id,
    st.id AS student_id,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    st.paternal_surname,
    st.maternal_surname,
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
    su.code AS subject_code,
    su.name AS subject_name,
    su.sort_order AS subject_order,
    c.code AS competency_code,
    c.name AS competency_name,
    c.sort_order AS competency_order,
    dc.requirement,
    dc.status,
    dc.body,
    dc.authored_at
   FROM descriptive_conclusions dc
     JOIN students st ON st.id = dc.student_id
     JOIN competencies c ON c.id = dc.competency_id
     JOIN subjects su ON su.id = c.subject_id
     JOIN academic_years ay ON ay.id = dc.academic_year_id
     LEFT JOIN terms t ON t.id = dc.term_id AND t.deleted_at IS NULL
     LEFT JOIN classes cl ON cl.id = dc.class_id AND cl.deleted_at IS NULL
     LEFT JOIN sections s ON s.id = cl.section_id AND s.deleted_at IS NULL
     LEFT JOIN grade_levels g ON g.id = s.grade_level_id AND g.deleted_at IS NULL
  WHERE dc.superseded_at IS NULL AND dc.deleted_at IS NULL AND st.deleted_at IS NULL AND c.deleted_at IS NULL AND su.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_attendance = PGView(
    schema="chat_api",
    signature="attendance",
    definition=r"""SELECT ar.id AS attendance_id,
    cs.id AS session_id,
    ar.session_date,
    st.id AS student_id,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    st.paternal_surname,
    st.maternal_surname,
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
    su.code AS subject_code,
    su.name AS subject_name,
    su.sort_order AS subject_order,
    ar.status,
    ar.minutes_late
   FROM attendance_records ar
     JOIN class_sessions cs ON cs.id = ar.session_id
     JOIN students st ON st.id = ar.student_id
     JOIN classes cl ON cl.id = ar.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = cs.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     LEFT JOIN terms t ON t.id = cs.term_id AND t.deleted_at IS NULL
  WHERE ar.deleted_at IS NULL AND cs.deleted_at IS NULL AND st.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL""",
)

SOURCE_TABLES = (
    "learning_experiences, experience_competencies, planned_evidences, "
    "assessments, scores, descriptive_conclusions, class_sessions, attendance_records"
)


def upgrade() -> None:
    op.execute(f"grant select on {SOURCE_TABLES} to mawta_chat_api")
    for view in (
        chat_api_planning,
        chat_api_assessments,
        chat_api_conclusions,
        chat_api_attendance,
    ):
        op.create_entity(view)
    for name in ("planning", "assessments", "conclusions", "attendance"):
        op.execute(f"alter view chat_api.{name} owner to mawta_chat_api")
        op.execute(f"grant select on chat_api.{name} to mawta_chat")
    op.execute(
        "comment on view chat_api.planning is 'Experiencias de aprendizaje del colegio: estado (borrador/planificada), competencias vinculadas y evidencias planificadas por clase y periodo.'"
    )
    op.execute(
        "comment on view chat_api.assessments is 'Evidencias y evaluaciones por clase y periodo, con conteos agregados de valoraciones vigentes (scores).'"
    )
    op.execute(
        "comment on view chat_api.conclusions is 'DATOS PERSONALES DE MENORES (académico, oficial). Conclusiones descriptivas vigentes por estudiante, competencia y periodo.'"
    )
    op.execute(
        "comment on view chat_api.attendance is 'DATOS PERSONALES DE MENORES (conductuales). Registros vigentes de asistencia por sesión y estudiante.'"
    )


def downgrade() -> None:
    for view in (
        chat_api_attendance,
        chat_api_conclusions,
        chat_api_assessments,
        chat_api_planning,
    ):
        op.drop_entity(view)
    op.execute(f"revoke select on {SOURCE_TABLES} from mawta_chat_api")
