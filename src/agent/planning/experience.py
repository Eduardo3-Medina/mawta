"""The experience proposal: shown for review, never saved by the agent (the teacher saves it with
POST /classes/{id}/experiences)."""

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
    system,
    text_of,
    unprocessable,
)
from repo import planning_plan as plan_repo


@dataclass
class _State:
    chosen: list[UUID]
    term: plan_repo.PlanTerm
    mode: str


def _tool_for_mode(mode: str) -> Tool:
    """Give each planning mode the smallest response schema it needs."""
    if mode == "alternative":
        return Tool(
            name="proponer_situacion_alternativa",
            description="Reescribe únicamente la situación significativa según lo que pidió el docente.",
            properties={
                "situation_text": {
                    "type": "string",
                    "description": "La situación alternativa, conservando los saltos de párrafo cuando ayuden a leerla.",
                }
            },
            required=["situation_text"],
        )
    return Tool(
        name="proponer_experiencia",
        description="Propone una experiencia de aprendizaje para que el docente la revise.",
        properties={
            "title": {
                "type": "string",
                "description": "Título corto de la experiencia (máximo 8 palabras).",
            },
            "situation_text": {
                "type": "string",
                "description": "Situación significativa de 3 a 6 oraciones, con una o dos preguntas retadoras al final.",
            },
            "competency_ids": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Ids de las competencias curriculares que la experiencia permite desarrollar.",
            },
            "starts_on": {"type": "string", "description": "Primer día, formato YYYY-MM-DD."},
            "ends_on": {"type": "string", "description": "Último día, formato YYYY-MM-DD."},
        },
        required=["title", "situation_text", "competency_ids", "starts_on", "ends_on"],
    )


async def prepare(conn: AsyncConnection, gen: dict[str, Any]) -> Prepared:
    inp: dict[str, Any] = gen["input"] or {}
    try:
        term_id = UUID(inp["term_id"]) if inp.get("term_id") else None
        competency_ids: list[Any] = inp.get("competency_ids") or []
        chosen = [UUID(s) for s in competency_ids]
        mode: Any = inp.get("mode") or "proposal"
        current_situation: Any = inp.get("current_situation") or ""
        revision_request: Any = inp.get("revision_request") or ""
        if not all(isinstance(v, str) for v in (mode, current_situation, revision_request)):
            raise ValueError
        if mode not in {"proposal", "alternative"} or not chosen:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise unprocessable("bad_request", "el pedido de propuesta no es válido") from None

    cur = await plan_repo.get_curriculum(conn, gen["class_id"])
    term = await plan_repo.resolve_plan_term(
        conn, gen["class_id"], term_id or None, datetime.now().date()
    )
    plan = await plan_repo.get_plan(conn, gen["class_id"], term)
    windows = await usable_windows(conn, gen["class_id"], term) if mode == "proposal" else []
    if mode == "proposal" and not windows:
        raise unprocessable(
            "no_free_weeks", "No quedan semanas libres en este periodo para una experiencia nueva."
        )

    by_id = {c["id"]: c for c in cur["competencies"]}
    ctx = [f'<curriculum grade="{cur["grade"]["code"]}" cycle="{cur["grade"]["cycle"]}">']
    for cid in chosen:
        if cid not in by_id:
            raise unprocessable(
                "competency_not_in_subject", "esa competencia no es del área de esta clase"
            )
        c = by_id[cid]
        standard = c["standard"]
        if not standard or not standard["text"].strip():
            raise unprocessable(
                "no_standard", "Falta el estándar de una competencia para este ciclo."
            )
        ctx.append(f"Competency id={cid}: {c['name']}")
        ctx.append(f"Cycle standard: {standard['text']}")
    ctx.append("</curriculum>")

    pr: list[str] = []
    if mode == "proposal":
        pr = [
            f"Term: {term.name}, from {term.public()['starts_on']} through {term.public()['ends_on']}.",
            "",
            "Available date windows (no other experience scheduled), including class-day counts:",
            *[f"- {w.starts_on} through {w.ends_on}: {w.class_dates} class days" for w in windows],
        ]
        if plan["non_teaching_days"]:
            pr += ["", "Non-teaching days (holidays, breaks, and school planning days):"]
            for n in plan["non_teaching_days"]:
                label = n["label"] if n["label"] is not None else n["kind"]
                if n["from"] == n["to"]:
                    pr.append(f"- {n['from']}: {label}")
                else:
                    pr.append(f"- {n['from']} through {n['to']}: {label}")
    pr += [
        "",
        "Use exactly these competencies and their complete cycle standards: "
        + ", ".join(str(i) for i in chosen),
    ]
    if mode == "alternative":
        pr += [
            "",
            "Mode: alternative situation. Write teacher-facing text in clear Peruvian Spanish. Preserve the selected competencies and cycle standards.",
        ]
        if current_situation.strip():
            pr.append(f"<current_situation>\n{current_situation.strip()}\n</current_situation>")
        if revision_request.strip():
            pr.append(
                f"<teacher_requested_change>\n{revision_request.strip()}\n</teacher_requested_change>"
            )
    else:
        pr += [
            "",
            "Mode: learning experience proposal. Follow the experience.md instructions. Do not ask follow-up questions.",
        ]
    return Prepared(
        spec=Spec(
            system=system("experience", "\n".join(ctx)),
            prompt="\n".join(pr) + "\n",
            tool=_tool_for_mode(mode),
            max_tokens=2800 if mode == "proposal" else 900,
        ),
        state=_State(
            chosen=chosen,
            term=term,
            mode=mode,
        ),
    )


async def apply(conn: AsyncConnection, gen: dict[str, Any], prepared: Prepared, answer: Any) -> Any:
    st: _State = prepared.state
    a = decode(answer)
    if st.mode == "alternative":
        situation = text_of(a.get("situation_text")).strip()
        if not situation:
            raise InvalidAnswer("situation_text no puede ir vacío")
        return {"alternative": {"situation_text": situation}}

    title = clean(text_of(a.get("title")))
    situation = text_of(a.get("situation_text")).strip()
    starts_on, ends_on = text_of(a.get("starts_on")), text_of(a.get("ends_on"))
    if not title or not situation:
        raise InvalidAnswer("title y situation_text son obligatorios y no pueden ir vacíos")

    competencies = st.chosen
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
