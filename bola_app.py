import streamlit as st
import pandas as pd
import requests
from scipy.stats import poisson
from datetime import datetime

# ==========================================
# 1. KONFIGURASI API
# ==========================================
API_KEY = "71ab91c9045e4718ad3240093d7c7766" 
BASE_URL = "https://api.football-data.org/v4"
HEADERS = {'X-Auth-Token': API_KEY}

# ==========================================
# 2. ENGINE DATA
# ==========================================
@st.cache_data(ttl=3600)
def get_league_data(competition_code="PL"):
    url = f"{BASE_URL}/competitions/{competition_code}/standings"
    try:
        response = requests.get(url, headers=HEADERS)
        if response.status_code != 200: return pd.DataFrame()

        data = response.json()
        standings = data['standings'][0]['table']
        team_list = []
        for team in standings:
            raw_form = team.get('form')
            form_str = "DDDDD" if raw_form is None else raw_form.replace(',', '')
            
            team_list.append({
                'ID': team['team']['id'], 
                'Team': team['team']['name'],
                'Played': team['playedGames'],
                'Goals_Scored': team['goalsFor'],
                'Goals_Conceded': team['goalsAgainst'],
                'Points': team['points'],
                'Crest': team['team']['crest'],
                'Form': form_str 
            })
        return pd.DataFrame(team_list)
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=600)
def get_team_matches(team_id):
    url = f"{BASE_URL}/teams/{team_id}/matches?status=FINISHED&limit=10"
    try:
        response = requests.get(url, headers=HEADERS)
        if response.status_code != 200: return []
        data = response.json()
        return data['matches']
    except:
        return []

# ==========================================
# 3. ALGORITMA
# ==========================================
def calculate_form_weight(form_string):
    if not form_string: return 1.0
    points = 0
    for char in form_string:
        if char == 'W': points += 3
        elif char == 'D': points += 1
    weight = 0.95 + (points / 15) * 0.20
    return weight

def predict_match_advanced(home_team, away_team, df):
    avg_goals_scored = df['Goals_Scored'].mean() / df['Played'].mean()
    avg_goals_conceded = df['Goals_Conceded'].mean() / df['Played'].mean()
    
    home_stats = df[df['Team'] == home_team].iloc[0]
    away_stats = df[df['Team'] == away_team].iloc[0]

    home_attack = (home_stats['Goals_Scored'] / home_stats['Played']) / avg_goals_scored
    home_defense = (home_stats['Goals_Conceded'] / home_stats['Played']) / avg_goals_conceded
    away_attack = (away_stats['Goals_Scored'] / away_stats['Played']) / avg_goals_scored
    away_defense = (away_stats['Goals_Conceded'] / away_stats['Played']) / avg_goals_conceded

    home_form = calculate_form_weight(home_stats['Form'])
    away_form = calculate_form_weight(away_stats['Form'])
    HOME_ADVANTAGE = 1.15 

    home_xg = home_attack * away_defense * avg_goals_scored * HOME_ADVANTAGE * home_form
    away_xg = away_attack * home_defense * avg_goals_scored * away_form

    return home_xg, away_xg, home_stats, away_stats

def format_match_history(matches, team_name):
    history_data = []
    for m in matches[-5:]: 
        is_home = m['homeTeam']['name'] == team_name
        opponent = m['awayTeam']['name'] if is_home else m['homeTeam']['name']
        score_home = m['score']['fullTime']['home']
        score_away = m['score']['fullTime']['away']
        
        result = "?"
        if is_home:
            if score_home > score_away: result = "WIN"
            elif score_home < score_away: result = "LOSE"
            else: result = "DRAW"
        else:
            if score_away > score_home: result = "WIN"
            elif score_away < score_home: result = "LOSE"
            else: result = "DRAW"
            
        history_data.append({
            "Tanggal": m['utcDate'][:10],
            "Lawan": opponent,
            "Skor": f"{score_home} - {score_away}",
            "Hasil": result
        })
    return pd.DataFrame(history_data[::-1])

# ==========================================
# 4. UI APLIKASI
# ==========================================
st.set_page_config(page_title="Bandar Killer AI Pro", layout="wide")

st.title("🎯 Football Value Hunter Pro")
st.caption("Support: Premier League, Championship, La Liga, Serie A")

# Sidebar
with st.sidebar:
    st.header("⚙️ Konfigurasi")
    league_options = [
        ('PL', '🇬🇧 Liga Inggris (Premier League)'), 
        ('ELC', '🇬🇧 Liga Inggris (Championship)'), 
        ('PD', '🇪🇸 Liga Spanyol (La Liga)'), 
        ('SA', '🇮🇹 Liga Italia (Serie A)'),
        ('BL1', '🇩🇪 Liga Jerman (Bundesliga)'),
        ('FL1', '🇫🇷 Liga Prancis (Ligue 1)')
    ]
    league_code = st.selectbox("Pilih Liga", league_options, format_func=lambda x: x[1])
    if st.button("🔄 Refresh Data API"): st.rerun()

# Load Data Utama
df = get_league_data(league_code[0])

# --- SESSION STATE MANAGEMENT (Untuk Tombol Reset) ---
if "sel_home" not in st.session_state: st.session_state["sel_home"] = None
if "sel_away" not in st.session_state: st.session_state["sel_away"] = None
if "odds_h" not in st.session_state: st.session_state["odds_h"] = None
if "odds_d" not in st.session_state: st.session_state["odds_d"] = None
if "odds_a" not in st.session_state: st.session_state["odds_a"] = None

def clear_all_inputs():
    st.session_state["sel_home"] = None
    st.session_state["sel_away"] = None
    st.session_state["odds_h"] = None
    st.session_state["odds_d"] = None
    st.session_state["odds_a"] = None

if not df.empty:
    # Header Tools
    col_title, col_reset = st.columns([4, 1])
    with col_title:
        st.subheader("Pilih Tim & Masukkan Odds")
    with col_reset:
        st.button("🔄 Reset Semua", on_click=clear_all_inputs, type="secondary", use_container_width=True)

    # --- INPUT TIM (SEKARANG BISA KOSONG/RESET) ---
    c1, c2 = st.columns(2)
    with c1: 
        # index=None artinya defaultnya kosong
        team_home = st.selectbox(
            "Tuan Rumah", 
            options=df['Team'].unique(), 
            index=None, 
            placeholder="Pilih Tim Tuan Rumah...",
            key="sel_home"
        )
    with c2: 
        # Filter opsi tim tamu agar tidak menampilkan tim tuan rumah yang sedang dipilih
        opsi_away = [x for x in df['Team'].unique() if x != team_home] if team_home else df['Team'].unique()
        
        team_away = st.selectbox(
            "Tim Tamu", 
            options=opsi_away, 
            index=None, 
            placeholder="Pilih Tim Tamu...",
            key="sel_away"
        )
    
    st.write("") # Spacer

    # --- INPUT ODDS ---
    oc1, oc2, oc3 = st.columns(3)
    with oc1: 
        odds_home = st.number_input(f"Odds Home", key="odds_h", value=None, placeholder="1.00", step=0.01)
    with oc2: 
        odds_draw = st.number_input("Odds Draw", key="odds_d", value=None, placeholder="1.00", step=0.01)
    with oc3: 
        odds_away = st.number_input(f"Odds Away", key="odds_a", value=None, placeholder="1.00", step=0.01)

    # Validasi: Tombol Analisis hanya aktif jika Tim sudah dipilih
    if team_home and team_away:
        if st.button("🔥 Hajar Analisis Lengkap", type="primary", use_container_width=True):
            
            # Default odds 1.0 jika kosong agar rumus tidak error
            calc_odds_home = odds_home if odds_home else 1.0
            calc_odds_draw = odds_draw if odds_draw else 1.0
            calc_odds_away = odds_away if odds_away else 1.0

            # 1. Analisis Matematis
            home_xg, away_xg, h_stats, a_stats = predict_match_advanced(team_home, team_away, df)
            
            # 2. Ambil History
            with st.spinner(f"Sedang menganalisis {team_home} vs {team_away}..."):
                home_matches = get_team_matches(h_stats['ID'])
                away_matches = get_team_matches(a_stats['ID'])

            # --- HEADER HASIL ---
            c_h, c_v, c_a = st.columns([1,0.2,1])
            with c_h: 
                st.image(h_stats['Crest'], width=80)
                st.markdown(f"**{team_home}**")
            with c_v: st.markdown("## VS")
            with c_a: 
                st.image(a_stats['Crest'], width=80)
                st.markdown(f"**{team_away}**")

            st.divider()

            # --- TABEL HISTORY ---
            col_hist1, col_hist2 = st.columns(2)
            with col_hist1:
                st.caption(f"Performa {team_home} (5 Laga Terakhir)")
                if home_matches: st.dataframe(format_match_history(home_matches, team_home), hide_index=True, use_container_width=True)
                else: st.warning("Data historis tidak tersedia.")
            with col_hist2:
                st.caption(f"Performa {team_away} (5 Laga Terakhir)")
                if away_matches: st.dataframe(format_match_history(away_matches, team_away), hide_index=True, use_container_width=True)
                else: st.warning("Data historis tidak tersedia.")
            
            # --- H2H ---
            h2h_data = []
            for m in home_matches:
                is_home_match = m['homeTeam']['name'] == team_home
                opponent = m['awayTeam']['name'] if is_home_match else m['homeTeam']['name']
                if opponent == team_away:
                    score = f"{m['score']['fullTime']['home']} - {m['score']['fullTime']['away']}"
                    winner = "Draw"
                    if m['score']['winner'] == 'HOME_TEAM': winner = m['homeTeam']['name']
                    elif m['score']['winner'] == 'AWAY_TEAM': winner = m['awayTeam']['name']
                    h2h_data.append({"Tanggal": m['utcDate'][:10], "Skor": score, "Pemenang": winner})
            
            st.caption("Head-to-Head Musim Ini")
            if h2h_data: st.table(pd.DataFrame(h2h_data))
            else: st.info("Belum ada pertemuan musim ini.")

            st.divider()

            # --- PROBABILITAS ---
            home_prob, draw_prob, away_prob = 0, 0, 0
            for i in range(10):
                for j in range(10):
                    prob = poisson.pmf(i, home_xg) * poisson.pmf(j, away_xg)
                    if i > j: home_prob += prob
                    elif i == j: draw_prob += prob
                    else: away_prob += prob

            # Value Check
            val_home = (home_prob * calc_odds_home) - 1
            val_draw = (draw_prob * calc_odds_draw) - 1
            val_away = (away_prob * calc_odds_away) - 1

            def display_value_card(label, prob, odds, value):
                color = "green" if (value > 0.05 and odds > 1.0) else "red"
                msg = "✅ VALUE BET" if color == "green" else "❌ NO VALUE"
                border_style = f"2px solid {color}" if color == "green" else "1px solid #ddd"
                bg_color = "#e8f5e9" if color == "green" else "#ffebee"
                
                st.markdown(f"""
                <div style="padding:15px; border-radius:12px; border:{border_style}; text-align:center; background-color: {bg_color}; box-shadow: 2px 2px 5px rgba(0,0,0,0.1);">
                    <div style="font-size:14px; color:#555;">{label}</div>
                    <div style="font-size:26px; font-weight:bold; margin: 5px 0;">{prob*100:.1f}%</div>
                    <div style="font-size:12px; margin-bottom:10px;">Bandar: {odds}</div>
                    <div style="font-weight:bold; color:{color}; padding:5px; border-top:1px solid #ccc; background-color:white; border-radius:5px;">
                        {msg} <br><span style="font-size:12px">Margin: {value*100:.1f}%</span>
                    </div>
                </div>
                """, unsafe_allow_html=True)

            c_v1, c_v2, c_v3 = st.columns(3)
            with c_v1: display_value_card(f"Win Home", home_prob, calc_odds_home, val_home)
            with c_v2: display_value_card("Draw", draw_prob, calc_odds_draw, val_draw)
            with c_v3: display_value_card(f"Win Away", away_prob, calc_odds_away, val_away)

            st.markdown(f"<br><center style='color:gray; font-size:12px;'>Estimasi Gol (xG): {team_home} <b>{home_xg:.2f}</b> - <b>{away_xg:.2f}</b> {team_away}</center>", unsafe_allow_html=True)
    
    else:
        st.info("👈 Silakan pilih Tim Tuan Rumah & Tim Tamu di atas untuk memulai.")

else:
    st.info("Sedang mengambil data liga...")