"""One colour per NFL team, bright enough to read on the page's dark surfaces. Used only where a thing IS a
team (a team's card, the glow behind an open player); a bar's colour always means something else."""

COLORS = {
    "ARI": "#c41f4c", "ATL": "#d4213b", "BAL": "#6a4bc4", "BUF": "#2e6be0", "CAR": "#1496dc", "CHI": "#ee5a1c",
    "CIN": "#fb6a2a", "CLE": "#ff6a2b", "DAL": "#3f7be0", "DEN": "#fb5a22", "DET": "#1590d8", "GB": "#3f9a5c",
    "HOU": "#d23a4e", "IND": "#3566c9", "JAX": "#12a0ac", "KC": "#e6313f", "LAC": "#1ea0e0", "LAR": "#ffb01f",
    "LV": "#b4bbc0", "MIA": "#06adb6", "MIN": "#7f48cc", "NE": "#4a6fb8", "NO": "#d6bf8e", "NYG": "#2a5bd0",
    "NYJ": "#239a67", "PHI": "#0c858c", "PIT": "#ffc02e", "SEA": "#6cc02c", "SF": "#cc1f2b", "TB": "#dd2a22",
    "TEN": "#5ea3e6", "WAS": "#b03a4c",
}  # fmt: skip

# what he may type for a team besides its code: the city and the nickname
CITIES = {
    "ARI": "Arizona Cardinals", "ATL": "Atlanta Falcons", "BAL": "Baltimore Ravens", "BUF": "Buffalo Bills",
    "CAR": "Carolina Panthers", "CHI": "Chicago Bears", "CIN": "Cincinnati Bengals", "CLE": "Cleveland Browns",
    "DAL": "Dallas Cowboys", "DEN": "Denver Broncos", "DET": "Detroit Lions", "GB": "Green Bay Packers",
    "HOU": "Houston Texans", "IND": "Indianapolis Colts", "JAX": "Jacksonville Jaguars", "KC": "Kansas City Chiefs",
    "LAC": "Los Angeles Chargers", "LAR": "Los Angeles Rams", "LV": "Las Vegas Raiders", "MIA": "Miami Dolphins",
    "MIN": "Minnesota Vikings", "NE": "New England Patriots", "NO": "New Orleans Saints", "NYG": "New York Giants",
    "NYJ": "New York Jets", "PHI": "Philadelphia Eagles", "PIT": "Pittsburgh Steelers", "SEA": "Seattle Seahawks",
    "SF": "San Francisco 49ers", "TB": "Tampa Bay Buccaneers", "TEN": "Tennessee Titans", "WAS": "Washington Commanders",
}  # fmt: skip
