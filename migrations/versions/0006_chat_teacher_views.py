# pyright: reportAttributeAccessIssue=false
# (alembic_utils adds op.create_entity / op.drop_entity at runtime, so pyright cannot see them.)
"""Add chat_api views for evaluation criteria, voice notes and teacher activity.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-28

Exposes chat_api.criteria, chat_api.voice_notes (with full student name and raw transcript,
excluding binary audio bytes) and chat_api.teacher_activity (granting mawta_chat_api only the
non-credential columns of public.users).
"""

from collections.abc import Sequence

from alembic import op
from alembic_utils.pg_view import PGView

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

chat_api_criteria = PGView(
    schema="chat_api",
    signature="criteria",
    definition=r"""SELECT ec.id AS criterion_id,
    le.id AS experience_id,
    le.title AS experience_title,
    le.status AS experience_status,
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
    c.code AS competency_code,
    c.name AS competency_name,
    titular.teacher_id,
    titular.display_name AS teacher,
    ec.description,
    ec.proposed_by,
    ec.accepted_at
   FROM evaluation_criteria ec
     JOIN learning_experiences le ON le.id = ec.experience_id
     JOIN classes cl ON cl.id = le.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN academic_years ay ON ay.id = le.academic_year_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     JOIN competencies c ON c.id = ec.competency_id
     JOIN terms t ON t.id = le.term_id
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT te.id AS teacher_id,
            te.display_name
           FROM class_teachers ct
             JOIN teachers te ON te.id = ct.teacher_id
          WHERE ct.class_id = cl.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND te.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date)
          ORDER BY ct.starts_on DESC
         LIMIT 1) titular ON true
  WHERE ec.deleted_at IS NULL AND ec.is_active AND le.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND ay.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL AND c.deleted_at IS NULL AND t.deleted_at IS NULL""",
)

chat_api_voice_notes = PGView(
    schema="chat_api",
    signature="voice_notes",
    definition=r"""SELECT vn.id AS voice_note_id,
    te.id AS teacher_id,
    te.display_name AS teacher,
    st.id AS student_id,
    concat_ws(' '::text, COALESCE(st.preferred_name, st.given_name), st.paternal_surname, st.maternal_surname) AS full_name,
    cl.id AS class_id,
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
    vn.recorded_at,
    vn.duration_ms,
    vn.transcription_status,
    vn.attribution_status,
    vn.transcript
   FROM voice_notes vn
     JOIN teachers te ON te.id = vn.teacher_id
     JOIN students st ON st.id = vn.student_id
     JOIN classes cl ON cl.id = vn.class_id
     JOIN sections s ON s.id = cl.section_id
     JOIN grade_levels g ON g.id = s.grade_level_id
     JOIN courses co ON co.id = cl.course_id
     JOIN subjects su ON su.id = co.subject_id
     JOIN class_sessions cs ON cs.id = vn.session_id
     JOIN academic_years ay ON ay.id = cs.academic_year_id
     LEFT JOIN terms t ON t.id = cs.term_id AND t.deleted_at IS NULL
  WHERE vn.deleted_at IS NULL AND te.deleted_at IS NULL AND st.deleted_at IS NULL AND cl.deleted_at IS NULL AND s.deleted_at IS NULL AND g.deleted_at IS NULL AND co.deleted_at IS NULL AND su.deleted_at IS NULL AND cs.deleted_at IS NULL AND ay.deleted_at IS NULL""",
)

chat_api_teacher_activity = PGView(
    schema="chat_api",
    signature="teacher_activity",
    definition=r"""SELECT te.id AS teacher_id,
    te.display_name AS teacher,
    te.title,
    te.status,
    u.last_login_at,
    COALESCE(cls.classes_count, 0) AS classes_count,
    COALESCE(cls.subjects, ARRAY[]::text[]) AS subjects,
    COALESCE(exp.experiences_total, 0) AS experiences_total,
    COALESCE(exp.experiences_confirmed, 0) AS experiences_confirmed,
    COALESCE(exp.experiences_draft, 0) AS experiences_draft,
    COALESCE(crit.criteria_accepted, 0) AS criteria_accepted,
    COALESCE(crit.criteria_pending, 0) AS criteria_pending,
    COALESCE(crit.criteria_from_mawta, 0) AS criteria_from_mawta,
    COALESCE(asmt.assessments_count, 0) AS assessments_count,
    COALESCE(sc.scores_recorded, 0) AS scores_recorded,
    sc.last_score_at,
    COALESCE(vn.voice_notes_count, 0) AS voice_notes_count,
    COALESCE(vn.voice_notes_last_30d, 0) AS voice_notes_last_30d,
    vn.last_voice_note_at,
    COALESCE(ses.sessions_started, 0) AS sessions_started,
    COALESCE(ses.attendance_sessions, 0) AS attendance_sessions,
    COALESCE(dc.conclusions_final, 0) AS conclusions_final,
    COALESCE(dc.conclusions_draft, 0) AS conclusions_draft,
    COALESCE(ag.agent_generations_count, 0) AS agent_generations_count,
    ag.last_generation_at,
    GREATEST(u.last_login_at, exp.last_experience_at, sc.last_score_at, vn.last_voice_note_at, ses.last_session_at, dc.last_conclusion_at, ag.last_generation_at) AS last_activity_at
   FROM teachers te
     JOIN memberships m ON m.id = te.membership_id
     JOIN users u ON u.id = m.user_id
     CROSS JOIN school tn
     LEFT JOIN LATERAL ( SELECT count(DISTINCT c.id)::integer AS classes_count,
            array_agg(DISTINCT su.name ORDER BY su.name) AS subjects
           FROM class_teachers ct
             JOIN classes c ON c.id = ct.class_id
             JOIN sections s ON s.id = c.section_id
             JOIN academic_years ay ON ay.id = s.academic_year_id
             JOIN courses co ON co.id = c.course_id
             JOIN subjects su ON su.id = co.subject_id
          WHERE ct.teacher_id = te.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND ct.starts_on <= (now() AT TIME ZONE tn.timezone)::date AND (ct.ends_on IS NULL OR ct.ends_on >= (now() AT TIME ZONE tn.timezone)::date) AND c.deleted_at IS NULL AND s.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text AND co.deleted_at IS NULL AND su.deleted_at IS NULL AND NOT su.is_tutoria) cls ON true
     LEFT JOIN LATERAL ( SELECT count(DISTINCT le.id)::integer AS experiences_total,
            count(DISTINCT le.id) FILTER (WHERE le.status = 'planificada'::text)::integer AS experiences_confirmed,
            count(DISTINCT le.id) FILTER (WHERE le.status = 'borrador'::text)::integer AS experiences_draft,
            max(le.updated_at) AS last_experience_at
           FROM learning_experiences le
             JOIN academic_years ay ON ay.id = le.academic_year_id
             JOIN class_teachers ct ON ct.class_id = le.class_id
          WHERE ct.teacher_id = te.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND le.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) exp ON true
     LEFT JOIN LATERAL ( SELECT count(DISTINCT ec.id) FILTER (WHERE ec.accepted_at IS NOT NULL)::integer AS criteria_accepted,
            count(DISTINCT ec.id) FILTER (WHERE ec.accepted_at IS NULL)::integer AS criteria_pending,
            count(DISTINCT ec.id) FILTER (WHERE ec.proposed_by = 'mawta'::text)::integer AS criteria_from_mawta
           FROM evaluation_criteria ec
             JOIN learning_experiences le ON le.id = ec.experience_id
             JOIN academic_years ay ON ay.id = le.academic_year_id
             JOIN class_teachers ct ON ct.class_id = le.class_id
          WHERE ct.teacher_id = te.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND ec.deleted_at IS NULL AND ec.is_active AND le.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) crit ON true
     LEFT JOIN LATERAL ( SELECT count(DISTINCT a.id)::integer AS assessments_count
           FROM assessments a
             JOIN classes c ON c.id = a.class_id
             JOIN sections s ON s.id = c.section_id
             JOIN academic_years ay ON ay.id = s.academic_year_id
             JOIN class_teachers ct ON ct.class_id = a.class_id
          WHERE ct.teacher_id = te.id AND ct.role = 'titular'::text AND ct.deleted_at IS NULL AND a.deleted_at IS NULL AND (a.status = ANY (ARRAY['published'::text, 'closed'::text])) AND c.deleted_at IS NULL AND s.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) asmt ON true
     LEFT JOIN LATERAL ( SELECT count(*)::integer AS scores_recorded,
            max(sc_1.recorded_at) AS last_score_at
           FROM scores sc_1
             JOIN classes c ON c.id = sc_1.class_id
             JOIN sections s ON s.id = c.section_id
             JOIN academic_years ay ON ay.id = s.academic_year_id
          WHERE sc_1.recorded_by_id = te.id AND sc_1.superseded_at IS NULL AND sc_1.deleted_at IS NULL AND c.deleted_at IS NULL AND s.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) sc ON true
     LEFT JOIN LATERAL ( SELECT count(*)::integer AS voice_notes_count,
            count(*) FILTER (WHERE vn_1.recorded_at >= (now() - '30 days'::interval))::integer AS voice_notes_last_30d,
            max(vn_1.recorded_at) AS last_voice_note_at
           FROM voice_notes vn_1
             JOIN class_sessions cs ON cs.id = vn_1.session_id
             JOIN academic_years ay ON ay.id = cs.academic_year_id
          WHERE vn_1.teacher_id = te.id AND vn_1.deleted_at IS NULL AND cs.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) vn ON true
     LEFT JOIN LATERAL ( SELECT count(*) FILTER (WHERE cs.started_by_id = te.id)::integer AS sessions_started,
            count(*) FILTER (WHERE cs.attendance_taken_by_id = te.id)::integer AS attendance_sessions,
            max(GREATEST(cs.actual_start_at, cs.attendance_taken_at)) AS last_session_at
           FROM class_sessions cs
             JOIN academic_years ay ON ay.id = cs.academic_year_id
          WHERE (cs.started_by_id = te.id OR cs.attendance_taken_by_id = te.id) AND cs.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) ses ON true
     LEFT JOIN LATERAL ( SELECT count(*) FILTER (WHERE dc_1.status = 'final'::text)::integer AS conclusions_final,
            count(*) FILTER (WHERE dc_1.status = 'draft'::text)::integer AS conclusions_draft,
            max(dc_1.authored_at) AS last_conclusion_at
           FROM descriptive_conclusions dc_1
             JOIN academic_years ay ON ay.id = dc_1.academic_year_id
          WHERE dc_1.authored_by_id = te.id AND dc_1.superseded_at IS NULL AND dc_1.deleted_at IS NULL AND ay.deleted_at IS NULL AND ay.status = 'active'::text) dc ON true
     LEFT JOIN LATERAL ( SELECT count(*)::integer AS agent_generations_count,
            max(ag_1.created_at) AS last_generation_at
           FROM agent_generations ag_1
          WHERE ag_1.requested_by = te.id AND (ag_1.agent = ANY (ARRAY['planning'::text, 'conclusions'::text])) AND ag_1.status = 'completed'::text) ag ON true
  WHERE te.deleted_at IS NULL AND m.deleted_at IS NULL AND u.deleted_at IS NULL""",
)

SOURCE_TABLES = "evaluation_criteria, voice_notes, agent_generations, memberships"


def upgrade() -> None:
    op.execute(f"grant select on {SOURCE_TABLES} to mawta_chat_api")
    op.execute("grant select (id, last_login_at, deleted_at) on public.users to mawta_chat_api")
    for view in (chat_api_criteria, chat_api_voice_notes, chat_api_teacher_activity):
        op.create_entity(view)
    for name in ("criteria", "voice_notes", "teacher_activity"):
        op.execute(f"alter view chat_api.{name} owner to mawta_chat_api")
        op.execute(f"grant select on chat_api.{name} to mawta_chat")
    op.execute(
        "comment on view chat_api.criteria is 'Criterios de evaluación activos vinculados a experiencias de aprendizaje, competencias y docente titular.'"
    )
    op.execute(
        "comment on view chat_api.voice_notes is 'DATOS PERSONALES DE MENORES (conductual). Notas de voz vigentes con docente, estudiante y transcripción completa (sin audio binario).'"
    )
    op.execute(
        "comment on view chat_api.teacher_activity is 'Actividad operativa y adopción de Mawta por docente en el año escolar activo.'"
    )


def downgrade() -> None:
    for view in (chat_api_teacher_activity, chat_api_voice_notes, chat_api_criteria):
        op.drop_entity(view)
    op.execute("revoke select on public.users from mawta_chat_api")
    op.execute(f"revoke select on {SOURCE_TABLES} from mawta_chat_api")
