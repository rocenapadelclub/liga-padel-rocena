import streamlit as st
import gspread
import pandas as pd
import hmac
import hashlib
import secrets as pysecrets
import re
import unicodedata
from gspread.utils import rowcol_to_a1
from datetime import datetime

st.set_page_config(page_title="Liga de Pádel Roceña", page_icon="🎾", layout="wide")

st.markdown("""
<style>
.block-container {max-width: 1200px; padding-top: 1.2rem; padding-bottom: 3rem;}
div.stButton > button {width: 100%; border-radius: 9px; min-height: 40px;}
[data-testid="stMetric"] {background: rgba(128,128,128,.08); padding: 10px; border-radius: 10px;}
</style>
""", unsafe_allow_html=True)

st.title("🎾 Liga de Pádel Roceña")
USER_HEADERS = ["Usuario", "Password_hash", "Jugador", "Rol", "Activo"]
PHASES = ["Fase 1", "Fase 2", "Fase 3"]
DIVISIONS = ["D1", "D2", "D3"]
PLAYERS_HEADERS = ["ID", "Jugador", "Nivel_Inicial", "Activo"]
PHASE_HEADERS = ["Fase", "Estado", "Fecha_Inicio", "Fecha_Fin", "Notas"]
DIVISION_HEADERS = ["Fase", "Division", "Jugador", "Procedencia"]
MATCH_HEADERS = [
    "Partido_ID", "Fase", "Division", "Jornada", "Fecha", "Hora", "Pista",
    "Pareja_A_1", "Pareja_A_2", "Pareja_B_1", "Pareja_B_2",
    "Sets_A", "Sets_B",
    "Set1_A", "Set1_B",
    "Set2_A", "Set2_B",
    "Set3_A", "Set3_B",
    "Jugado", "Observaciones"
]

CLASS_HEADERS = [
    "Tipo", "Fase", "Division", "Jugador", "Posicion", "PJ", "PG", "PP",
    "Ratio", "Sets_Favor", "Sets_Contra", "Diferencia_Sets",
    "Juegos_Favor", "Juegos_Contra", "Diferencia_Juegos", "Fecha_Cierre"
]

def norm(x):
    return str(x or "").strip().lower()

def norm_name(x):
    x = unicodedata.normalize("NFKD", str(x or ""))
    x = "".join(c for c in x if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", x).strip().lower()

def hash_password(password):
    salt = pysecrets.token_hex(16)
    iterations = 200000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"

def verify_password(password, stored):
    try:
        algorithm, iterations, salt, digest_saved = stored.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations)).hex()
        return hmac.compare_digest(digest, digest_saved)
    except Exception:
        return False

def gen_password():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(pysecrets.choice(alphabet) for _ in range(10))

def gen_username(name, existing):
    base = unicodedata.normalize("NFKD", str(name))
    base = "".join(c for c in base if not unicodedata.combining(c))
    base = re.sub(r"[^a-zA-Z0-9]+", ".", base.lower()).strip(".") or "jugador"
    candidate, n = base, 2
    existing = {norm(x) for x in existing}
    while candidate in existing:
        candidate = f"{base}{n}"
        n += 1
    return candidate

@st.cache_resource
def connect_google():
    credentials = dict(st.secrets["gcp_service_account"])
    gc = gspread.service_account_from_dict(credentials)
    book = gc.open_by_key(st.secrets["spreadsheet_id"])
    required = {
        "Jugadores": PLAYERS_HEADERS,
        "Fases": PHASE_HEADERS,
        "Divisiones": DIVISION_HEADERS,
        "Partidos": MATCH_HEADERS,
        "Clasificaciones": CLASS_HEADERS,
        "Usuarios": USER_HEADERS,
    }
    worksheets = {}
    for name, headers in required.items():
        try:
            ws = book.worksheet(name)
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(title=name, rows=300, cols=max(len(headers), 15))
            ws.update(range_name="A1", values=[headers])
        if not ws.get_all_values():
            ws.update(range_name="A1", values=[headers])
        worksheets[name] = ws
    return worksheets

try:
    W = connect_google()
except Exception as e:
    st.error("No se ha podido conectar con Google Sheets. Comprueba los secretos y los permisos.")
    st.exception(e)
    st.stop()

def records(sheet):
    return W[sheet].get_all_records()

def read_players():
    return [str(r.get("Jugador", "")).strip() for r in records("Jugadores")
            if str(r.get("Jugador", "")).strip() and norm(r.get("Activo", "Si")) in ("si","sí","1","true","activo")]

def read_users():
    out = []
    for r in records("Usuarios"):
        if str(r.get("Usuario", "")).strip():
            out.append({"usuario":str(r.get("Usuario","")).strip(),
                        "password_hash":str(r.get("Password_hash","")).strip(),
                        "jugador":str(r.get("Jugador","")).strip(),
                        "rol":norm(r.get("Rol","jugador")),
                        "activo":str(r.get("Activo","Si")).strip()})
    return out

def read_matches():
    rows = W["Partidos"].get_all_records()
    return [dict(r, _row=i+2) for i, r in enumerate(rows) if str(r.get("Partido_ID","")).strip()]

def read_divisions():
    return records("Divisiones")

def read_phases():
    return records("Fases")

def active_members(phase, division=None):
    rows = [r for r in read_divisions() if norm(r.get("Fase")) == norm(phase)]
    if division:
        rows = [r for r in rows if norm(r.get("Division")) == norm(division)]
    return [str(r.get("Jugador","")).strip() for r in rows if str(r.get("Jugador","")).strip()]

def authenticate(username, password, users):
    admin_user = str(st.secrets.get("admin_username", "admin")).strip()
    admin_password = str(st.secrets["app_password"])
    if norm(username) == norm(admin_user) and hmac.compare_digest(password.encode(), admin_password.encode()):
        return {"usuario":admin_user, "rol":"admin", "jugador":""}
    for u in users:
        if norm(u["usuario"]) == norm(username):
            if norm(u["activo"]) not in ("si","sí","true","1","activo"):
                return None
            if verify_password(password, u["password_hash"]):
                return {"usuario":u["usuario"], "rol":"jugador", "jugador":u["jugador"]}
    return None

users = read_users()
if not st.session_state.get("authenticated"):
    st.subheader("Acceso a la liga")
    with st.form("login"):
        username = st.text_input("Usuario")
        password = st.text_input("Contraseña", type="password")
        submit = st.form_submit_button("Entrar", use_container_width=True)
    if submit:
        identity = authenticate(username, password, users)
        if identity:
            st.session_state["authenticated"] = True
            st.session_state["identity"] = identity
            st.rerun()
        else:
            st.error("Usuario o contraseña incorrectos, o cuenta inactiva.")
    st.stop()

identity = st.session_state.get("identity", {})
is_admin = identity.get("rol") == "admin"
current_player = identity.get("jugador", "")
if not is_admin:
    current_user = next((u for u in users if norm(u["usuario"]) == norm(identity.get("usuario"))), None)
    if not current_user or norm(current_user["activo"]) not in ("si","sí","true","1","activo") or not current_player:
        st.session_state.clear()
        st.error("Cuenta inactiva o sin jugador asociado.")
        st.stop()

players = read_players()
matches = read_matches()
phases = read_phases()
divisions = read_divisions()
phase_names = [str(r.get("Fase")) for r in phases if str(r.get("Fase","")).strip()] or PHASES
phase_status = {str(r.get("Fase")):str(r.get("Estado","")) for r in phases}
default_phase = next((p for p in phase_names if norm(phase_status.get(p)) == "en curso"), phase_names[0])
st.caption(f"Sesión: {'Administrador' if is_admin else current_player}")

def participants(match):
    return [str(match.get(k,"")).strip() for k in ("Pareja_A_1","Pareja_A_2","Pareja_B_1","Pareja_B_2") if str(match.get(k,"")).strip()]

def is_played(match):
    return norm(match.get("Jugado")) in ("si","sí","true","1")

def valid_score(a, b):
    return (a == 2 and b in (0,1)) or (b == 2 and a in (0,1))
def valid_set(a, b):
    return (
        (a == 6 and 0 <= b <= 4) or
        (b == 6 and 0 <= a <= 4) or
        (a == 7 and b in (5, 6)) or
        (b == 7 and a in (5, 6))
    )

def parse_match_score(data):
    sets = []
    for i in range(1, 4):
        a = str(data.get(f"Set{i}_A", "")).strip()
        b = str(data.get(f"Set{i}_B", "")).strip()

        if not a and not b:
            continue

        if not a or not b:
            raise ValueError(f"Falta el marcador del set {i}.")

        a, b = int(a), int(b)

        if not valid_set(a, b):
            raise ValueError(f"Marcador inválido en el set {i}: {a}-{b}.")

        sets.append((a, b))

    if len(sets) < 2:
        raise ValueError("Debes introducir al menos dos sets.")

    wins_a = sum(1 for a, b in sets if a > b)
    wins_b = sum(1 for a, b in sets if b > a)

    if wins_a == 2 and len(sets) == 2:
        pass
    elif wins_b == 2 and len(sets) == 2:
        pass
    elif wins_a == 1 and wins_b == 1 and len(sets) == 3:
        if sets[2][0] == sets[2][1]:
            raise ValueError("El tercer set no puede terminar empatado.")
    else:
        raise ValueError("El resultado debe terminar 2-0, 2-1, 0-2 o 1-2.")

    return sets, wins_a, wins_b

def format_match_score(data):
    try:
        sets, wins_a, wins_b = parse_match_score(data)
        detail = " / ".join(f"{a}-{b}" for a, b in sets)
        return f"{detail}  ({wins_a}-{wins_b})"
    except Exception:
        return "Pendiente de resultado"
 def get_match_stats(m):
    set_keys = [
        "Set1_A", "Set1_B", "Set2_A",
        "Set2_B", "Set3_A", "Set3_B"
    ]

    if any(str(m.get(k, "")).strip() for k in set_keys):
        sets, wins_a, wins_b = parse_match_score(m)

        games_a = sum(a for a, b in sets)
        games_b = sum(b for a, b in sets)

        return wins_a, wins_b, games_a, games_b

    # Compatibilidad con resultados antiguos sin detalle de juegos
    a, b = int(m.get("Sets_A")), int(m.get("Sets_B"))

    if not valid_score(a, b):
        raise ValueError("Resultado de sets inválido.")

    return a, b, 0, 0       

def calc_standings(phase, division, match_rows=None):
    members = active_members(phase, division)

    stats = {
        p: {
            "PJ": 0, "PG": 0, "PP": 0,
            "SF": 0, "SC": 0,
            "JF": 0, "JC": 0
        }
        for p in members
    }

    warnings = []
    rows = match_rows if match_rows is not None else matches

    for m in rows:
        if norm(m.get("Fase")) != norm(phase):
            continue
        if norm(m.get("Division")) != norm(division):
            continue
        if not is_played(m):
            continue

        try:
            sets_a, sets_b, games_a, games_b = get_match_stats(m)
        except Exception as e:
            warnings.append(f'{m.get("Partido_ID")}: {str(e)}')
            continue

        ps = participants(m)

        if len(ps) != 4 or len(set(map(norm_name, ps))) != 4:
            warnings.append(f'{m.get("Partido_ID")}: jugadores incorrectos.')
            continue

        if any(p not in stats for p in ps):
            warnings.append(f'{m.get("Partido_ID")}: jugador fuera de la división.')
            continue

        for p in ps:
            stats[p]["PJ"] += 1

        for p in ps[:2]:
            stats[p]["SF"] += sets_a
            stats[p]["SC"] += sets_b
            stats[p]["JF"] += games_a
            stats[p]["JC"] += games_b

            if sets_a > sets_b:
                stats[p]["PG"] += 1
            else:
                stats[p]["PP"] += 1

        for p in ps[2:]:
            stats[p]["SF"] += sets_b
            stats[p]["SC"] += sets_a
            stats[p]["JF"] += games_b
            stats[p]["JC"] += games_a

            if sets_b > sets_a:
                stats[p]["PG"] += 1
            else:
                stats[p]["PP"] += 1

    out = []

    for player, s in stats.items():
        diff_sets = s["SF"] - s["SC"]
        diff_games = s["JF"] - s["JC"]
        ratio = s["PG"] / s["PJ"] if s["PJ"] else 0

        out.append({
            "Jugador": player,
            **s,
            "Ratio_num": ratio,
            "Ratio": f"{ratio*100:.1f}%",
            "Diferencia_Sets": diff_sets,
            "Juegos_Favor": s["JF"],
            "Juegos_Contra": s["JC"],
            "Diferencia_Juegos": diff_games
        })

    out.sort(
        key=lambda x: (
            -x["Ratio_num"],
            -x["Diferencia_Sets"],
            -x["Diferencia_Juegos"],
            x["Jugador"].casefold()
        )
    )

    for i, row in enumerate(out, 1):
        row["Pos."] = i

    return pd.DataFrame(out), warnings

def calc_historical():
    stats = {
        p: {
            "PJ": 0, "PG": 0, "PP": 0,
            "SF": 0, "SC": 0,
            "JF": 0, "JC": 0
        }
        for p in players
    }

    for m in matches:
        if not is_played(m):
            continue

        try:
            sets_a, sets_b, games_a, games_b = get_match_stats(m)
        except Exception:
            continue

        ps = participants(m)

        if len(ps) != 4 or len(set(map(norm_name, ps))) != 4:
            continue

        for p in ps:
            if p not in stats:
                stats[p] = {
                    "PJ": 0, "PG": 0, "PP": 0,
                    "SF": 0, "SC": 0,
                    "JF": 0, "JC": 0
                }

        for p in ps[:2]:
            s = stats[p]
            s["PJ"] += 1
            s["SF"] += sets_a
            s["SC"] += sets_b
            s["JF"] += games_a
            s["JC"] += games_b

            if sets_a > sets_b:
                s["PG"] += 1
            else:
                s["PP"] += 1

        for p in ps[2:]:
            s = stats[p]
            s["PJ"] += 1
            s["SF"] += sets_b
            s["SC"] += sets_a
            s["JF"] += games_b
            s["JC"] += games_a

            if sets_b > sets_a:
                s["PG"] += 1
            else:
                s["PP"] += 1

    out = []

    for p, s in stats.items():
        ratio = s["PG"] / s["PJ"] if s["PJ"] else 0

        out.append({
            "Jugador": p,
            **s,
            "Ratio_num": ratio,
            "Ratio": f"{ratio*100:.1f}%",
            "Diferencia_Sets": s["SF"] - s["SC"],
            "Juegos_Favor": s["JF"],
            "Juegos_Contra": s["JC"],
            "Diferencia_Juegos": s["JF"] - s["JC"]
        })

    out.sort(
        key=lambda x: (
            -x["Ratio_num"],
            -x["Diferencia_Sets"],
            -x["Diferencia_Juegos"],
            x["Jugador"].casefold()
        )
    )

    for i, r in enumerate(out, 1):
        r["Pos."] = i

    return pd.DataFrame(out)

def update_match_row(row_number, updates):
    current = W["Partidos"].row_values(row_number)
    row = {
        h: (current[i] if i < len(current) else "")
        for i, h in enumerate(MATCH_HEADERS)
    }
    row.update(updates)
    values = [[row.get(h, "") for h in MATCH_HEADERS]]
    W["Partidos"].update(
        range_name=f"A{row_number}:U{row_number}",
        values=values
    )

def can_see_match(m):
    return is_admin or norm_name(current_player) in {norm_name(p) for p in participants(m)}

def show_match(m, allow_schedule=False, allow_result=False, key_prefix="match"):
    row = m["_row"]
    title = f"{m.get('Fase')} · {m.get('Division')} · Jornada {m.get('Jornada')}"
    with st.container(border=True):
        st.markdown(f"**{title}**")
        when = " · ".join(x for x in [str(m.get("Fecha","")).strip(), str(m.get("Hora","")).strip(), str(m.get("Pista","")).strip()] if x)
        if when: st.caption(when)
        a1,a2,b1,b2 = [str(m.get(k,"")).strip() for k in ("Pareja_A_1","Pareja_A_2","Pareja_B_1","Pareja_B_2")]
        if all([a1,a2,b1,b2]):
            st.markdown(f"**{a1} + {a2}**  vs  **{b1} + {b2}**")
        else:
            st.info("Partido pendiente de programación.")
        if is_played(m):
            st.success(f"Resultado: {format_match_score(m)}")
        elif all([a1, a2, b1, b2]):
            st.warning("Pendiente de resultado")

        if allow_schedule and is_admin:
            roster = active_members(str(m.get("Fase")), str(m.get("Division")))
            options = [""] + roster
            with st.form(f"schedule_{key_prefix}_{row}"):
                st.caption("Programación del partido")
                c1, c2, c3, c4 = st.columns(4)
                values = [a1, a2, b1, b2]
                keys = ["Pareja_A_1", "Pareja_A_2", "Pareja_B_1", "Pareja_B_2"]
                chosen = []
                for col, key, old in zip([c1, c2, c3, c4], keys, values):
                    with col:
                        chosen.append(st.selectbox(
                            key.replace("_", " "),
                            options,
                            index=options.index(old) if old in options else 0,
                            key=f"{key_prefix}_{row}_{key}"
                        ))

                c5, c6, c7 = st.columns(3)
                with c5:
                    date = st.text_input("Fecha (DD/MM/AAAA)", str(m.get("Fecha", "")), key=f"{key_prefix}_{row}_date")
                with c6:
                    time = st.text_input("Hora", str(m.get("Hora", "")), key=f"{key_prefix}_{row}_time")
                with c7:
                    court = st.text_input("Pista", str(m.get("Pista", "")), key=f"{key_prefix}_{row}_court")

                save = st.form_submit_button("Guardar programación", use_container_width=True)

            if save:
                chosen_nonempty = [x for x in chosen if x]
                if len(chosen_nonempty) not in (0, 4):
                    st.error("Asigna los cuatro jugadores o deja el partido completamente vacío.")
                elif len(set(map(norm_name, chosen_nonempty))) != len(chosen_nonempty):
                    st.error("Un jugador no puede aparecer dos veces en el mismo partido.")
                else:
                    update_match_row(row, dict(zip(keys, chosen), Fecha=date, Hora=time, Pista=court))
                    st.success("Programación guardada.")
                    st.rerun()

        if allow_result and (is_admin or (can_see_match(m) and not is_played(m))):
            if all([a1, a2, b1, b2]):
                with st.form(f"score_{key_prefix}_{row}"):
                    st.caption("Resultado por sets")

                    score_options = [""] + [str(x) for x in range(8)]
                    current_values = {
                        f"Set{i}_{side}": str(m.get(f"Set{i}_{side}", "")).strip()
                        for i in range(1, 4)
                        for side in ["A", "B"]
                    }

                    c1, c2 = st.columns(2)
                    with c1:
                        st.markdown("**Pareja A**")
                    with c2:
                        st.markdown("**Pareja B**")

                    set_values = {}
                    for i in range(1, 4):
                        st.markdown(f"**Set {i}**")
                        ca, cb = st.columns(2)
                        with ca:
                            old_a = current_values[f"Set{i}_A"]
                            set_values[f"Set{i}_A"] = st.selectbox(
                                f"Juegos pareja A - Set {i}",
                                score_options,
                                index=score_options.index(old_a) if old_a in score_options else 0,
                                key=f"{key_prefix}_{row}_set{i}_a"
                            )
                        with cb:
                            old_b = current_values[f"Set{i}_B"]
                            set_values[f"Set{i}_B"] = st.selectbox(
                                f"Juegos pareja B - Set {i}",
                                score_options,
                                index=score_options.index(old_b) if old_b in score_options else 0,
                                key=f"{key_prefix}_{row}_set{i}_b"
                            )

                    save_score = st.form_submit_button("Guardar resultado", use_container_width=True)

                if save_score:
                    if not is_admin and is_played(m):
                        st.error("El partido ya tiene resultado. Contacta con el administrador.")
                    else:
                        try:
                            sets, wins_a, wins_b = parse_match_score(set_values)

                            updates = {
                                **set_values,
                                "Sets_A": str(wins_a),
                                "Sets_B": str(wins_b),
                                "Jugado": "Si"
                            }

                            update_match_row(row, updates)
                            st.success("Resultado guardado.")
                            st.rerun()

                        except ValueError as e:
                            st.error(str(e))
def snapshot_phase(phase):
    all_rows=[]
    for div in DIVISIONS:
        df,_=calc_standings(phase,div)
        for _,r in df.iterrows():
           all_rows.append([
    "Fase", phase, div, r["Jugador"],
    int(r["Pos."]), int(r["PJ"]), int(r["PG"]), int(r["PP"]),
    float(r["Ratio_num"]),
    int(r["SF"]), int(r["SC"]), int(r["Diferencia_Sets"]),
    int(r["JF"]), int(r["JC"]), int(r["Diferencia_Juegos"]),
    datetime.now().strftime("%d/%m/%Y %H:%M")
])
    ws=W["Clasificaciones"]
    old=ws.get_all_values()
    if old:
        keep=[old[0]]+[r for r in old[1:] if len(r)>1 and norm(r[1])!=norm(phase)]
        ws.clear()
        ws.update(range_name="A1",values=keep)
    if all_rows:
        ws.append_rows(all_rows, value_input_option="USER_ENTERED")

def close_phase(phase):
    phase_matches=[m for m in matches if norm(m.get("Fase"))==norm(phase)]
    if len(phase_matches)!=17:
        raise ValueError(f"{phase}: se esperan 17 huecos de partido y hay {len(phase_matches)}.")
    if not all(is_played(m) for m in phase_matches):
        raise ValueError("No se puede cerrar: hay partidos sin resultado.")
    expected={"D1":6,"D2":6,"D3":5}
    rankings={}
    for div,n in expected.items():
        members=active_members(phase,div)
        if len(members)!=n or len(set(map(norm_name,members)))!=n:
            raise ValueError(f"{phase} {div}: se necesitan {n} jugadores distintos.")
        div_matches=[m for m in phase_matches if norm(m.get("Division"))==norm(div)]
        target = {"D1": 6, "D2": 6, "D3": 5}[div]
        if len(div_matches)!=target:
            raise ValueError(f"{phase} {div}: se esperan {target} partidos.")
        counts={p:0 for p in members}
        for m in div_matches:
            ps=participants(m)
            if len(ps)!=4 or len(set(map(norm_name,ps)))!=4 or any(p not in members for p in ps):
                raise ValueError(f"{m.get('Partido_ID')}: asignación de jugadores incorrecta.")
            for p in ps: counts[p]+=1
        if any(v!=4 for v in counts.values()):
            raise ValueError(f"{phase} {div}: cada jugador debe tener exactamente 4 partidos. Revisa: {counts}")
        df,_=calc_standings(phase,div)
        rankings[div]=df
    snapshot_phase(phase)
    phase_rows=W["Fases"].get_all_records()
    phase_values=W["Fases"].get_all_values()
    for idx,row in enumerate(phase_rows,start=2):
        if norm(row.get("Fase"))==norm(phase):
            W["Fases"].update_cell(idx,2,"Cerrada")
    next_phase = PHASES[PHASES.index(phase)+1] if phase in PHASES and PHASES.index(phase)<2 else None
    movements=[]
    # Positions used for movement: D1 bottom two; D2 top two and bottom two; D3 top two.
    d1=list(rankings["D1"]["Jugador"])
    d2=list(rankings["D2"]["Jugador"])
    d3=list(rankings["D3"]["Jugador"])
    promote_d2=d2[:2]; relegate_d1=d1[-2:]
    promote_d3=d3[:2]; relegate_d2=d2[-2:]
    movements += [(p,"D1","D2","Descenso") for p in relegate_d1]
    movements += [(p,"D2","D1","Ascenso") for p in promote_d2]
    movements += [(p,"D2","D3","Descenso") for p in relegate_d2]
    movements += [(p,"D3","D2","Ascenso") for p in promote_d3]
    if next_phase:
        next_rows=[]
        next_d1=[p for p in d1 if p not in relegate_d1]+promote_d2
        next_d2=[p for p in d2 if p not in promote_d2 and p not in relegate_d2]+promote_d3+relegate_d1
        next_d3=[p for p in d3 if p not in promote_d3]+relegate_d2
        for div,roster in [("D1",next_d1),("D2",next_d2),("D3",next_d3)]:
            if len(roster)!={"D1":6,"D2":6,"D3":5}[div]:
                raise ValueError(f"El movimiento genera un tamaño incorrecto en {div}.")
            for p in roster:
                origin="Ascenso" if p in promote_d2+promote_d3 else ("Descenso" if p in relegate_d1+relegate_d2 else "Continúa")
                next_rows.append([next_phase,div,p,origin])
        ws=W["Divisiones"]
        existing=ws.get_all_values()
        keep=[existing[0]]+[r for r in existing[1:] if not (len(r)>0 and norm(r[0])==norm(next_phase))]
        ws.clear(); ws.update(range_name="A1",values=keep)
        if next_rows: ws.append_rows(next_rows,value_input_option="USER_ENTERED")
        for idx,row in enumerate(W["Fases"].get_all_records(),start=2):
            if norm(row.get("Fase"))==norm(next_phase):
                W["Fases"].update_cell(idx,2,"En curso")
    return movements, next_phase

# ----------------- Main navigation -----------------
phase_selected = st.selectbox("Fase", phase_names, index=phase_names.index(default_phase) if default_phase in phase_names else 0)
phase_matches = [m for m in matches if norm(m.get("Fase")) == norm(phase_selected)]
if is_admin:
    tabs = st.tabs(["📅 Calendario y programación","🏆 Clasificación de fase","📈 Histórico","🔁 Divisiones y movimientos","⚙️ Administración"])
    tab_calendar,tab_standings,tab_history,tab_divisions,tab_admin=tabs
else:
    tabs = st.tabs(["🙋 Mi calendario","🏆 Clasificación de fase","📈 Histórico","🔁 Divisiones"])
    tab_calendar,tab_standings,tab_history,tab_divisions=tabs

with tab_calendar:
    st.subheader("Calendario de la fase")
    visible=[m for m in phase_matches if is_admin or can_see_match(m)]
    if is_admin:
        visible=phase_matches
    if not visible:
        st.info("Todavía no tienes partidos asignados en esta fase.")
    for m in visible:
        show_match(m,allow_schedule=is_admin,allow_result=True,key_prefix=f"cal_{phase_selected}")

with tab_standings:
    st.subheader(f"Clasificación · {phase_selected}")
    selected_div = st.selectbox("División",DIVISIONS,key=f"div_stand_{phase_selected}")
    df,warns=calc_standings(phase_selected,selected_div)
    st.caption("Orden: porcentaje de victorias (PG/PJ) y, en caso de empate, diferencia de sets.")
    if not is_admin:
        st.info("La clasificación se calcula con los resultados registrados. Solo se muestran los jugadores de la división seleccionada.")
    st.dataframe(
    df[[
        "Pos.", "Jugador", "PJ", "PG", "PP", "Ratio",
        "SF", "SC", "Diferencia_Sets",
        "JF", "JC", "Diferencia_Juegos"
    ]].rename(columns={
        "JF": "Juegos_Favor",
        "JC": "Juegos_Contra"
    }),
    use_container_width=True,
    hide_index=True
)
    for w in warns: st.warning(w)
    if not is_admin:
        own=df[df["Jugador"].apply(lambda x:norm_name(x)==norm_name(current_player))]
        if not own.empty:
            st.metric("Tu posición en la división",int(own.iloc[0]["Pos."]))

with tab_history:
    st.subheader("Clasificación histórica acumulada")
    hist=calc_historical()
    st.caption("Ratio histórico = victorias acumuladas / partidos jugados acumulados. Desempate: diferencia total de sets.")
    st.dataframe(
    hist[[
        "Pos.", "Jugador", "PJ", "PG", "PP", "Ratio",
        "SF", "SC", "Diferencia_Sets",
        "JF", "JC", "Diferencia_Juegos"
    ]].rename(columns={
        "JF": "Juegos_Favor",
        "JC": "Juegos_Contra"
    }),
    use_container_width=True,
    hide_index=True
)
    if not is_admin:
        own=hist[hist["Jugador"].apply(lambda x:norm_name(x)==norm_name(current_player))]
        if not own.empty:
            st.subheader("Tu historial")
            st.dataframe(own[["Jugador","PJ","PG","PP","Ratio","SF","SC","Diferencia_Sets"]],use_container_width=True,hide_index=True)
            personal=[m for m in matches if norm_name(current_player) in {norm_name(p) for p in participants(m)}]
            if personal:
                st.dataframe(pd.DataFrame([{"Fase":m["Fase"],"División":m["Division"],"Jornada":m["Jornada"],
                    "Compañero":next((p for p in participants(m) if norm_name(p)!=norm_name(current_player) and
                    ((norm_name(p)==norm_name(m.get("Pareja_A_2")) and norm_name(current_player)==norm_name(m.get("Pareja_A_1"))) or
                     (norm_name(p)==norm_name(m.get("Pareja_A_1")) and norm_name(current_player)==norm_name(m.get("Pareja_A_2"))) or
                     (norm_name(p)==norm_name(m.get("Pareja_B_2")) and norm_name(current_player)==norm_name(m.get("Pareja_B_1"))) or
                     (norm_name(p)==norm_name(m.get("Pareja_B_1")) and norm_name(current_player)==norm_name(m.get("Pareja_B_2"))))),""),
                    "Resultado":f'{m.get("Sets_A","")}-{m.get("Sets_B","")}' if is_played(m) else "Pendiente"} for m in personal]),use_container_width=True,hide_index=True)

with tab_divisions:
    st.subheader(f"Composición de divisiones · {phase_selected}")
    for div in DIVISIONS:
        roster=active_members(phase_selected,div)
        with st.expander(f"{div} · {len(roster)} jugadores",expanded=(div=="D1")):
            st.write(", ".join(roster) if roster else "Pendiente de definir.")
    if is_admin:
        st.caption("Los ascensos y descensos se aplican al cerrar la fase, con los resultados definitivos.")

if is_admin:
    with tab_admin:
        st.subheader("Administración")
        st.markdown("**Cerrar fase y aplicar ascensos/descensos**")
        st.warning("Esta acción valida los 17 resultados, los 4 partidos por jugador y las plantillas 5/6/6. Después guarda la clasificación y prepara la fase siguiente.")
        if st.button(f"Cerrar {phase_selected} y procesar movimientos",type="primary",use_container_width=True):
            try:
                moves,next_phase=close_phase(phase_selected)
                st.success(f"{phase_selected} cerrada correctamente.")
                if next_phase: st.success(f"Se han creado las divisiones de {next_phase}.")
                else: st.info("Es la última fase. Se ha guardado la clasificación final; los movimientos quedan como referencia para la siguiente temporada.")
                st.dataframe(pd.DataFrame(moves,columns=["Jugador","Desde","Hacia","Movimiento"]),use_container_width=True,hide_index=True)
                st.rerun()
            except Exception as e:
                st.error(str(e))
        st.divider()
        st.subheader("Cuentas de jugadores")
        existing_players={norm_name(u["jugador"]) for u in users if u["jugador"]}
        missing=[p for p in players if norm_name(p) not in existing_players]
        if missing and st.button("Crear cuentas para jugadores pendientes"):
            created=[]
            for p in missing:
                username=gen_username(p,[u["usuario"] for u in users]+[x["Usuario"] for x in created])
                password=gen_password()
                W["Usuarios"].append_row([username,hash_password(password),p,"jugador","Si"])
                created.append({"Jugador":p,"Usuario":username,"Contraseña temporal":password})
            st.session_state["new_accounts"]=created
            st.rerun()
        if st.session_state.get("new_accounts"):
            st.warning("Entrega las contraseñas temporales de forma privada. No se guardan en texto plano.")
            st.dataframe(pd.DataFrame(st.session_state["new_accounts"]),use_container_width=True,hide_index=True)
            csv= pd.DataFrame(st.session_state["new_accounts"]).to_csv(index=False).encode("utf-8-sig")
            st.download_button("Descargar credenciales CSV",csv,"credenciales_liga.csv","text/csv")
        accounts=read_users()
        if accounts:
            st.dataframe(pd.DataFrame([{"Usuario":u["usuario"],"Jugador":u["jugador"],"Activo":u["activo"]} for u in accounts]),use_container_width=True,hide_index=True)
            user_to_reset=st.selectbox("Restablecer contraseña de", [u["usuario"] for u in accounts])
            if st.button("Generar contraseña nueva"):
                vals=W["Usuarios"].get_all_values()
                for i,row in enumerate(vals[1:],start=2):
                    if row and norm(row[0])==norm(user_to_reset):
                        pw=gen_password()
                        W["Usuarios"].update_cell(i,2,hash_password(pw))
                        st.session_state["reset_pw"]={"user":user_to_reset,"pw":pw}
                        break
                st.rerun()
        if st.session_state.get("reset_pw"):
            st.success(f"Contraseña temporal para {st.session_state['reset_pw']['user']}: {st.session_state['reset_pw']['pw']}")
        st.divider()
        st.subheader("Estado de las fases")
        st.dataframe(pd.DataFrame([{"Fase":r.get("Fase"),"Estado":r.get("Estado")} for r in phases]),use_container_width=True,hide_index=True)

st.divider()
if st.button("Cerrar sesión"):
    st.session_state.clear()
    st.rerun()
st.caption("Liga de Pádel Roceña · Datos sincronizados con Google Sheets")
