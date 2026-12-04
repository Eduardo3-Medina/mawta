"""Guidance and experience proposals are shown for review, never saved by the agent. The teacher
saves the final proposal with POST /classes/{id}/experiences."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncConnection

from agent import InvalidAnswer, Prepared, Spec
from agent.llm import Tool
from agent.planning import (
    clean,
    decode,
    strings_of,
    system,
    text_of,
    unprocessable,
)
from repo import planning_plan as plan_repo


@dataclass
class _State:
    offered: set[UUID]
    chosen: list[UUID]
    term: plan_repo.PlanTerm
    mode: str
    clarification_answer: str


EXPERIENCE_TOOL = Tool(
    name="proponer_experiencia",
    description="Ayuda al docente a precisar una decisión pedagógica o propone una experiencia.",
    properties={
        "action": {
            "type": "string",
            "enum": ["ask", "agreement", "proposal", "alternative"],
            "description": "Conversation turn, confirmed intention, full experience, or alternative situation.",
        },
        "question": {
            "type": "string",
            "description": "Una pregunta concreta para ayudar al docente a precisar su intención.",
        },
        "options": {
            "type": "array",
            "items": {"type": "string"},
            "description": "De dos a cuatro caminos concretos entre los que el docente puede elegir.",
        },
        "title": {
            "type": "string",
            "description": "Título corto de la experiencia (máximo 8 palabras).",
        },
        "situation_text": {
            "type": "string",
            "description": "Situación significativa de 3 a 6 oraciones, con una o dos preguntas "
            "retadoras al final.",
        },
        "competency_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Ids de las competencias del área que trabaja la experiencia.",
        },
        "starts_on": {
            "type": "string",
            "description": "Primer día, YYYY-MM-DD, dentro de una ventana libre.",
        },
        "ends_on": {
            "type": "string",
            "description": "Último día, YYYY-MM-DD, dentro de la misma ventana libre.",
        },
        "agreement_summary": {
            "type": "string",
            "description": "Brief learning intention Mawta asks the teacher to confirm.",
        },
        "alternative_situation_text": {
            "type": "string",
            "description": "Alternative version of the situation that preserves the agreed intention.",
        },
    },
    required=[
        "action",
        "question",
        "options",
        "title",
        "situation_text",
        "competency_ids",
        "starts_on",
        "ends_on",
        "agreement_summary",
        "alternative_situation_text",
    ],
)


def _status_text(status: str) -> str:
    return {
        "toca": "toca este trimestre",
        "planificada": "ya planificada en este trimestre",
    }.get(status, "puede esperar")


async def prepare(conn: AsyncConnection, gen: dict[str, Any]) -> Prepared:
    inp: dict[str, Any] = gen["input"] or {}
    try:
        term_id = UUID(inp["term_id"]) if inp.get("term_id") else None
        competency_ids: list[Any] = inp.get("competency_ids") or []
        chosen = [UUID(s) for s in competency_ids]
        idea_text: Any = inp.get("idea_text") or ""
        context_text: Any = inp.get("context_text") or ""
        clarification_answer: Any = inp.get("clarification_text") or ""
        mode = inp.get("mode") or "proposal"
        current_situation = inp.get("current_situation") or ""
        revision_request = inp.get("revision_request") or ""
        conversation = inp.get("conversation") or []
        if not all(
            isinstance(v, str)
            for v in (
                idea_text,
                context_text,
                clarification_answer,
                mode,
                current_situation,
                revision_request,
            )
        ) or not isinstance(conversation, list):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise unprocessable("bad_request", "el pedido de propuesta no es válido") from None

    cur = await plan_repo.get_curriculum(conn, gen["class_id"])
    term = await plan_repo.resolve_plan_term(
        conn, gen["class_id"], term_id or None, datetime.now().date()
    )
    plan = await plan_repo.get_plan(conn, gen["class_id"], term)
    windows = await usable_windows(conn, gen["class_id"], term)
    if mode == "proposal" and not windows:
        raise unprocessable(
            "no_free_weeks", "No quedan semanas libres en este periodo para una experiencia nueva."
        )

    offered = {c["id"] for c in cur["competencies"]}
    for cid in chosen:
        if cid not in offered:
            raise unprocessable(
                "competency_not_in_subject", "esa competencia no es del área de esta clase"
            )
    status = {c["id"]: c["status"] for c in plan["competencies"]}

    ctx = [f'<curriculo grado="{cur["grade"]["code"]}">']
    for c in cur["competencies"]:
        ctx.append(f"Competencia id={c['id']}: {c['name']}")
        ctx += [f"  - Capacidad: {cap['name']}" for cap in c["capabilities"]]
        ctx += [f"  - Desempeño del grado: {p['text']}" for p in c["performances"]]
    ctx.append("</curriculo>")

    pr = [
        f"Periodo: {term.name}, del {term.public()['starts_on']} al {term.public()['ends_on']}.",
        "",
    ]
    pr.append("Ventanas libres (sin otra experiencia), con sus días de clase:")
    pr += [f"- del {w.starts_on} al {w.ends_on}: {w.class_dates} días de clase" for w in windows]
    if plan["non_teaching_days"]:
        pr += ["", "Días sin clases (feriados, vacaciones y días de gestión):"]
        for n in plan["non_teaching_days"]:
            label = n["label"] if n["label"] is not None else n["kind"]
            if n["from"] == n["to"]:
                pr.append(f"- {n['from']}: {label}")
            else:
                pr.append(f"- del {n['from']} al {n['to']}: {label}")
    pr += ["", "Seguimiento de competencias en el año:"]
    pr += [
        f"- id={c['id']} {c['name']}: {_status_text(status.get(c['id'], ''))}"
        for c in cur["competencies"]
    ]
    if chosen:
        pr += ["", "El docente eligió estas competencias (usa exactamente estas): "
               + ", ".join(str(i) for i in chosen)]  # fmt: skip
    elif mode == "proposal":
        pr += ["", "El docente no eligió competencias: elige tú entre 1 y 3 del área."]
    else:
        pr += ["", "Todavía no hay competencias elegidas. No selecciones ninguna en esta etapa."]
    pr += ["", f"<idea_del_docente>\n{idea_text.strip()}\n</idea_del_docente>"]
    if clarification_answer.strip():
        pr += [
            "",
            "<precision_elegida_por_el_docente>",
            clarification_answer.strip(),
            "</precision_elegida_por_el_docente>",
        ]
    if context_text.strip():
        pr += ["", f"<contexto_del_docente>\n{context_text.strip()}\n</contexto_del_docente>"]
    else:
        pr += [
            "",
            "Contexto del docente: ninguno. No incluyas ningún evento, feria, aniversario, "
            "campaña ni actividad social.",
        ]
    if mode == "conversation":
        pr += [
            "",
            "Mode: teacher guidance conversation. Do not draft an experience or choose competencies yet.",
            "Read the full conversation and respond to the teacher's latest message. If a concrete learning decision is still missing, use action=ask with one short question and 2 to 4 options. If the learning intention is clear, use action=agreement and summarize the shared intention in agreement_summary. The summary must say what students will do or learn and invite the teacher to confirm or adjust it.",
            "If the conversation is empty, start with a simple question about what the teacher wants students to do or learn with this topic.",
        ]
        pr += ["", "<dialogo>"]
        for turn in conversation:
            if not isinstance(turn, dict):
                raise unprocessable("bad_request", "el diálogo no es válido")
            speaker, message = turn.get("speaker"), turn.get("text")
            if speaker not in {"docente", "mawta"} or not isinstance(message, str):
                raise unprocessable("bad_request", "el diálogo no es válido")
            pr.append(f"{speaker}: {message.strip()}")
        pr.append("</dialogo>")
    elif mode == "alternative":
        if not current_situation.strip():
            raise unprocessable("bad_request", "falta la situación actual")
        pr += [
            "",
            "Mode: alternative situation. Preserve the topic and the agreed learning intention.",
            "Use the current situation as a reference, but write a meaningfully different version that fits the intention. Follow any change the teacher requested (for example, move the activity inside the school and have students work in pairs). If no change was requested, suggest a practical variation inside the classroom or school. Do not add field trips, campaigns, fairs, or other events the teacher did not mention.",
            "Return action=alternative and write only the new text in alternative_situation_text. Do not change competencies, title, or dates.",
            "",
            f"<situacion_actual>\n{current_situation.strip()}\n</situacion_actual>",
        ]
        if revision_request.strip():
            pr += [
                "",
                f"<teacher_requested_change>\n{revision_request.strip()}\n</teacher_requested_change>",
            ]
        if clarification_answer.strip():
            pr += [
                "",
                f"<agreed_learning_intention>\n{clarification_answer.strip()}\n</agreed_learning_intention>",
            ]
    elif mode == "proposal":
        pr += [
            "",
            "Mode: experience proposal. Use the teacher-confirmed learning intention and selected competencies.",
        ]
        if conversation:
            pr += ["", "<dialogo_acordado>"]
            for turn in conversation:
                if not isinstance(turn, dict):
                    raise unprocessable("bad_request", "el diálogo no es válido")
                speaker, message = turn.get("speaker"), turn.get("text")
                if speaker not in {"docente", "mawta"} or not isinstance(message, str):
                    raise unprocessable("bad_request", "el diálogo no es válido")
                pr.append(f"{speaker}: {message.strip()}")
            pr.append("</dialogo_acordado>")
    else:
        raise unprocessable("bad_request", "el modo de planificación no es válido")
    return Prepared(
        spec=Spec(
            system=system("experience", "\n".join(ctx)),
            prompt="\n".join(pr) + "\n",
            tool=EXPERIENCE_TOOL,
            max_tokens=3000,
        ),
        state=_State(
            offered=offered,
            chosen=chosen,
            term=term,
            mode=mode,
            clarification_answer=clarification_answer.strip(),
        ),
    )


async def apply(conn: AsyncConnection, gen: dict[str, Any], prepared: Prepared, answer: Any) -> Any:
    st: _State = prepared.state
    a = decode(answer)
    action = text_of(a.get("action"))
    if action == "ask":
        if st.mode != "conversation":
            raise InvalidAnswer("solo se pregunta durante el diálogo de orientación")
        question = clean(text_of(a.get("question")))
        options = [clean(option) for option in strings_of(a.get("options"))]
        options = [option for option in options if option]
        if not question or not 2 <= len(options) <= 4:
            raise InvalidAnswer("la pregunta debe incluir entre dos y cuatro opciones concretas")
        return {"guidance": {"question": question, "options": options}}
    if action == "agreement":
        if st.mode != "conversation":
            raise InvalidAnswer("solo se confirma un acuerdo durante el diálogo")
        summary = clean(text_of(a.get("agreement_summary")))
        if not summary:
            raise InvalidAnswer("agreement_summary no puede ir vacío")
        return {"agreement": {"summary": summary}}
    if action == "alternative":
        if st.mode != "alternative":
            raise InvalidAnswer("solo se propone una situación alternativa en ese modo")
        situation = clean(text_of(a.get("alternative_situation_text")))
        if not situation:
            raise InvalidAnswer("alternative_situation_text no puede ir vacío")
        return {"alternative": {"situation_text": situation}}
    if action not in ("", "proposal") or st.mode != "proposal":
        raise InvalidAnswer("action debe coincidir con el modo de planificación")

    title = clean(text_of(a.get("title")))
    situation = text_of(a.get("situation_text")).strip()
    competency_ids = strings_of(a.get("competency_ids"))
    starts_on, ends_on = text_of(a.get("starts_on")), text_of(a.get("ends_on"))
    if not title or not situation:
        raise InvalidAnswer("title y situation_text son obligatorios y no pueden ir vacíos")

    competencies = list(st.chosen)
    if not competencies:
        seen: set[UUID] = set()
        for s in competency_ids:
            try:
                cid = UUID(s.strip())
            except ValueError:
                continue
            if cid not in st.offered or cid in seen:
                continue
            seen.add(cid)
            competencies.append(cid)
        if not competencies:
            raise InvalidAnswer(
                "competency_ids debe tener al menos un id de competencia de la lista del currículo"
            )

    try:
        start, end = date.fromisoformat(starts_on.strip()), date.fromisoformat(ends_on.strip())
    except ValueError:
        raise InvalidAnswer("starts_on y ends_on deben ser fechas YYYY-MM-DD") from None

    windows = await usable_windows(conn, gen["class_id"], st.term)
    fitted = fit_dates(windows, start, end)
    if fitted is None:
        raise unprocessable(
            "no_free_weeks", "No quedan semanas libres en este periodo para una experiencia nueva."
        )
    start, end = fitted
    return {
        "proposal": {
            "title": title,
            "situation_text": situation,
            "competency_ids": competencies,
            "starts_on": start.isoformat(),
            "ends_on": end.isoformat(),
        }
    }


@dataclass
class Window:
    starts_on: str
    ends_on: str
    class_dates: int
    from_: date
    to: date


async def usable_windows(
    conn: AsyncConnection, class_id: UUID, term: plan_repo.PlanTerm
) -> list[Window]:
    """The term's free stretches that hold at least one class date: an experience in a stretch
    without classes could not be taught."""
    out: list[Window] = []
    for w in await plan_repo.free_windows(conn, class_id, term):
        if w["class_dates"] == 0:
            continue
        out.append(
            Window(
                w["starts_on"],
                w["ends_on"],
                w["class_dates"],
                date.fromisoformat(w["starts_on"]),
                date.fromisoformat(w["ends_on"]),
            )
        )
    return out


def fit_dates(windows: list[Window], start: date, end: date) -> tuple[date, date] | None:
    """Keep the model's dates when they lie inside one free window, and otherwise move them to the
    nearest window, keeping the requested length as far as the window allows. The model picks; the
    server guarantees the proposal can actually be saved (no overlap, inside the term)."""
    if not windows:
        return None
    for w in windows:
        if start >= w.from_ and end <= w.to and end >= start:
            return start, end
    days = (end - start).days + 1
    if days < 1 or days > 60:
        days = 14
    best = windows[0]
    best_dist = _distance(start, best)
    for w in windows[1:]:
        if (d := _distance(start, w)) < best_dist:
            best, best_dist = w, d
    # Stay as close to the requested dates as the window allows: a window before them is used
    # from its end backwards, one after them from its start, one holding the start from that start.
    one = timedelta(days=1)
    if start > best.to:
        e = best.to
        s = e - one * (days - 1)
        if s < best.from_:
            s = best.from_
    elif start < best.from_:
        s = best.from_
        e = s + one * (days - 1)
    else:
        s = start
        e = s + one * (days - 1)
    if e > best.to:
        e = best.to
    return s, e


def _distance(d: date, w: Window) -> float:
    """How far a date is from a window, in days (0 inside it)."""
    if d < w.from_:
        return (w.from_ - d).days
    if d > w.to:
        return (d - w.to).days
    return 0
