# Bengaluru Flood Watch Portal

Urban Flood Nowcasting, Citizen Alert Network, Safe-Route Planner, and EOC Command Portal for Bengaluru Urban.

## Features
- **ML Flood Nowcasting (`0–3h`)**: Random Forest classifier trained on 80,000 storm-junction scenarios across 40 Bengaluru junctions and 145 road corridors, with a live Rule-Based Formula baseline comparison.
- **Mobile / Gmail + Password Auth**: Register and sign in using Mobile Number or Gmail + Password with role support (`Citizen Subscriber`, `EOC Commander`, `Ward Maintenance Engineer`, `System Admin`).
- **Command Dashboard & Left-Aligned Portal Navigation**:
  1. Dashboard Overview (Monitored Streets, Peak Rainfalls, High Risk Zones, Blocked Drains, Citizen Alert Allocations, Area Sound Alert Sender)
  2. Rainfall Monitoring
  3. Interactive Flood Map (Leaflet GIS)
  4. Street Risk Analysis
  5. Safe Route (Flood-Weighted Dijkstra)
  6. Drainage Management
  7. EOC WAR ROOM (Tactical Sound Alarm & Escalation Board)
  8. EOC Commander (Mass Cell Broadcast Launcher)
  9. Ward Maintenance Engineer (Field Incident & Drain Clearance Queue)
  10. System Admin (User Role Management & Model Metrics)
- **Live Updates & News Column**: Real-time operational updates, IMD/BBMP/Traffic/Hydrology advisories, and citizen field reporting.
- **Sound Alerts & Mass Cell Broadcasts**: Web Audio synthesized subscriber chimes, emergency sirens, Mass Cell Broadcast alerts, and EOC tactical klaxon alarms.

## Setup & Run
```bash
cd app
pip install -r requirements.txt
python train_model.py
python app.py
```
Open `http://127.0.0.1:5000` in your browser (or `/login` for sign-in and registration).

## Project Structure
- `app/` — Flask backend (`app.py`, `portal_db.py`), ML pipeline (`features.py`, `locations.py`, `train_model.py`, `training_data.csv`), and frontend (`templates/`, `static/`).
- `diagrams/` — Portal data-flow and safe-route architecture diagrams.
- `LICENSE` — Copyright notice (`rohithvamshidcse`).
