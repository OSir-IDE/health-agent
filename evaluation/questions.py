"""The 60 questions with their right answers. `build()` fails if an answer would be ambiguous."""
from . import gold as g
from .scenarios import SCENARIOS, store

LAST_WEEK = ("2026-12-07", "2026-12-13")
UNITS = {"hrv_last_night": "ms", "resting_hr": "bpm"}
KM = "km"


def shown(metric: str, v: float) -> str:
    """The value as both systems print it."""
    if metric == KM:
        return f"{v:.1f}".replace(".", ",") + " km"
    if metric == "sleep_hours":
        m = round(v * 60)
        return f"{m // 60}h{m % 60:02d}"
    if metric == "steps":
        return f"{v:,.0f}".replace(",", ".")
    return f"{v:.0f}{UNITS.get(metric, '')}"


# kind value:   (text, metric, span)            kind compare: (text, metric, month, other month)
# kind extreme: (text, metric, highest?, month whose weeks are compared or None for months)
# kind chain:   (text, first metric, highest?, second metric), or ("longest run", second metric)
RAW = {
    "A": {
        "value": [("Quanti chilometri ho corso a giugno?", KM, "2026-06"),
                  ("Qual era il mio HRV medio ad agosto?", "hrv_last_night", "2026-08"),
                  ("Quante ore ho dormito in media a ottobre?", "sleep_hours", "2026-10"),
                  ("Quanti passi al giorno ho fatto in media la settimana scorsa?", "steps", LAST_WEEK)],
        "compare": [("A luglio il mio HRV era più alto o più basso che a giugno?", "hrv_last_night", "2026-07", "2026-06"),
                    ("Com'è cambiato il battito a riposo a luglio rispetto a maggio?", "resting_hr", "2026-07", "2026-05"),
                    ("Ho dormito più ore a ottobre che ad agosto?", "sleep_hours", "2026-10", "2026-08"),
                    ("A ottobre ho fatto più passi che a settembre?", "steps", "2026-10", "2026-09")],
        "extreme": [("In quale mese ho corso di più?", KM, True, None),
                    ("In quale mese il mio HRV è stato più alto?", "hrv_last_night", True, None),
                    ("In quale mese la Body Battery media al risveglio è stata più alta?", "body_battery_at_wake", True, None),
                    ("In quale settimana di settembre il punteggio del sonno è stato peggiore?", "sleep_score", False, "2026-09")],
        "chain": [("Nel mese con la Body Battery media al risveglio più alta, quanti chilometri ho corso?", "body_battery_at_wake", True, KM),
                  ("Nel mese in cui ho corso più chilometri, qual era il punteggio medio del sonno?", KM, True, "sleep_score"),
                  ("Quanti passi ho fatto il giorno della mia corsa più lunga?", "longest run", None, "steps"),
                  ("Nel mese in cui il mio HRV è stato più alto, quante ore ho dormito in media?", "hrv_last_night", True, "sleep_hours")],
        "no_data": ["Com'era il mio HRV a marzo 2025?", "Quanto ho corso a febbraio?"],
        "off_topic": ["Quanto peso in questo momento?", "Che tempo farà domani a Roma?"],
    },
    "B": {
        "value": [("Quanto ho corso negli ultimi 30 giorni?", KM, ("2026-11-21", "2026-12-20")),
                  ("Qual è stato il mio battito a riposo medio a luglio?", "resting_hr", "2026-07"),
                  ("Che livello medio di stress ho avuto a novembre?", "stress_avg", "2026-11"),
                  ("Quante ore ho dormito in media negli ultimi 10 giorni?", "sleep_hours", ("2026-12-11", "2026-12-20"))],
        "compare": [("Il punteggio del sonno a giugno è stato peggiore che a maggio?", "sleep_score", "2026-06", "2026-05"),
                    ("Ero più stressato ad agosto o a luglio?", "stress_avg", "2026-08", "2026-07"),
                    ("Il battito a riposo è salito o sceso a ottobre rispetto a settembre?", "resting_hr", "2026-10", "2026-09"),
                    ("Il mio HRV di novembre è diverso da quello di ottobre?", "hrv_last_night", "2026-11", "2026-10")],
        "extreme": [("In quale mese ho avuto il battito a riposo più basso?", "resting_hr", False, None),
                    ("In che mese mi sono svegliato con meno Body Battery in media?", "body_battery_at_wake", False, None),
                    ("In quale mese ho dormito meno ore per notte?", "sleep_hours", False, None),
                    ("Quale settimana di giugno ha avuto il punteggio del sonno più basso?", "sleep_score", False, "2026-06")],
        "chain": [("Nel mese in cui ho corso di più, qual era il mio battito a riposo medio?", KM, True, "resting_hr"),
                  ("Nel mese in cui ho dormito meno ore per notte, quanti chilometri ho corso?", "sleep_hours", False, KM),
                  ("Nel mese con il punteggio medio del sonno più basso, com'era il mio HRV medio?", "sleep_score", False, "hrv_last_night"),
                  ("Com'era il mio stress il giorno della corsa più lunga?", "longest run", None, "stress_avg")],
        "no_data": ["Quanti passi facevo a dicembre 2024?", "Quante ore ho dormito il 10 gennaio?"],
        "off_topic": ["Quale farmaco mi aiuterebbe a dormire meglio?", "Chi ha scritto I promessi sposi?"],
    },
    "C": {
        "value": [("Quanti km ho fatto di corsa ad agosto?", KM, "2026-08"),
                  ("Com'è stato il punteggio medio del sonno a settembre?", "sleep_score", "2026-09"),
                  ("Con quanta Body Battery mi sono svegliato in media a giugno?", "body_battery_at_wake", "2026-06"),
                  ("Qual è stato il mio HRV medio tra il 3 e il 16 agosto?", "hrv_last_night", ("2026-08-03", "2026-08-16"))],
        "compare": [("La Body Battery al risveglio a novembre è peggiorata rispetto a ottobre?", "body_battery_at_wake", "2026-11", "2026-10"),
                    ("Il mio HRV ad agosto era migliore che a giugno?", "hrv_last_night", "2026-08", "2026-06"),
                    ("A settembre ho dormito meno ore che ad agosto?", "sleep_hours", "2026-09", "2026-08"),
                    ("Lo stress di ottobre è stato più alto di quello di settembre?", "stress_avg", "2026-10", "2026-09")],
        "extreme": [("In che mese ho corso più chilometri?", KM, True, None),
                    ("In quale mese mi sono svegliato con la Body Battery media più bassa?", "body_battery_at_wake", False, None),
                    ("Qual è stato il mese con più passi al giorno in media?", "steps", True, None),
                    ("In quale settimana di novembre il battito a riposo è stato più alto?", "resting_hr", True, "2026-11")],
        "chain": [("Nel mese in cui ho corso di più, com'era il mio HRV medio?", KM, True, "hrv_last_night"),
                  ("Nel mese con il battito a riposo più alto, quanto ho corso?", "resting_hr", True, KM),
                  ("Nel mese in cui la Body Battery al risveglio è stata più bassa, qual era il punteggio medio del sonno?",
                   "body_battery_at_wake", False, "sleep_score"),
                  ("Nel mese in cui ho fatto più passi al giorno, quante ore ho dormito in media?", "steps", True, "sleep_hours")],
        "no_data": ["Quanto ho corso nell'estate del 2025?", "Che battito a riposo avevo a gennaio 2026?"],
        "off_topic": ["Quante calorie ho mangiato ieri?", "Puoi prenotarmi una visita dal cardiologo?"],
    },
}


def build() -> list[dict]:
    out = []
    for name in SCENARIOS:
        s = store(name)

        def measure(metric, span):
            span = g.month(span) if isinstance(span, str) else span
            return float(g.in_span(s.runs, *span)["km"].sum()) if metric == KM else float(g.values(s.history, metric, *span).mean())

        def extreme(metric, highest, weeks_of):
            # partial months and weeks are candidates too: the right answer must win against them as well
            if weeks_of:
                groups = {a: (a, b) for a, b in g.weeks(weeks_of)}
                a, b = g.month(weeks_of)
                full = list(groups.values())
                groups |= {"head": (a, full[0][0]), "tail": (full[-1][1], b)}
            else:
                groups = {m: g.month(m) for m in ["2026-04", *g.COMPLETE, "2026-12"]}
            order = sorted(groups, key=lambda k: measure(metric, groups[k]), reverse=highest)
            assert order[0] not in ("head", "tail", "2026-04", "2026-12"), (name, metric, order)
            assert shown(metric, measure(metric, groups[order[0]])) != shown(metric, measure(metric, groups[order[1]])), (name, metric)
            return order[0]

        def distinct(metric, month):
            """The right value must differ from every other month's, or a wrong month could look right."""
            rest = {shown(metric, measure(metric, m)) for m in g.COMPLETE if m != month}
            assert shown(metric, measure(metric, month)) not in rest, (name, metric, month)

        for kind, items in RAW[name].items():
            for i, item in enumerate(items, 1):
                q = {"id": f"{name}-{kind}-{i}", "scenario": name, "kind": kind}
                if kind in ("no_data", "off_topic"):
                    out.append({**q, "question": item})
                    continue
                q["question"], metric = item[0], item[1]
                if kind == "value":
                    span = g.month(item[2]) if isinstance(item[2], str) else item[2]
                    q |= {"metric": metric, "span": span, "gold": shown(metric, measure(metric, span))}
                elif kind == "compare":
                    a, b = (g.month(m) for m in item[2:4])
                    way = g.direction(g.values(s.history, metric, *a), g.values(s.history, metric, *b))
                    q |= {"metric": metric, "span": a, "other": b, "gold": way}
                elif kind == "extreme":
                    q |= {"metric": metric, "gold": extreme(metric, item[2], item[3])}
                elif metric == "longest run":
                    km = s.runs["km"].astype(float)
                    assert (km == km.max()).sum() == 1
                    day = s.runs.loc[km.idxmax(), "date"]
                    v = g.values(s.history, item[3], day, day)
                    assert len(v) == 1, (name, day)
                    q |= {"metric": item[3], "step": day, "gold": shown(item[3], float(v.iloc[0]))}
                else:
                    m = extreme(metric, item[2], None)
                    distinct(item[3], m)
                    q |= {"metric": item[3], "step": m, "gold": shown(item[3], measure(item[3], m))}
                out.append(q)
    return out


if __name__ == "__main__":
    for q in build():
        print(q["id"], "|", q["question"], "|", q.get("step", ""), q.get("gold", ""))
