import json, os

DAILY_FILE = os.path.expanduser("~/.profit_counter_daily.json")
STATE_FILE = os.path.expanduser("~/.profit_counter_state.json")

# Cambia esto por el primer día de tu periodo actual (formato YYYY-MM-DD)
start_date = "2026-08-01"

with open(DAILY_FILE, 'r') as f:
    daily = json.load(f)

total_seconds = 0.0
for date_str, data in daily.items():
    if date_str >= start_date and isinstance(data, dict):
        total_seconds += data.get("total", 0.0)

print(f"Segundos recuperados: {total_seconds:.2f}  (~{total_seconds/3600:.2f} horas)")

with open(STATE_FILE, 'r') as f:
    state = json.load(f)

state['total_seconds_worked'] = total_seconds

with open(STATE_FILE, 'w') as f:
    json.dump(state, f)

print("¡Estado restaurado con éxito!")