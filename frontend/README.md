# Step (e): dashboard

React 18 + Vite + react-leaflet + Recharts, port **5174**. Talks to the backend
(`python -m backend`, port 8100) through the Vite proxy, so start the backend first.

```powershell
cd frontend
npm install        # once
npm run dev        # http://localhost:5174
```

Pages (sidebar): Dashboard, Integrated Pipeline, Operations, Inventory, Reports,
GAT Analysis, Decisions, Metrics, Events. The map draws taluk outlines only (no map
tiles), so it works offline. Fonts load from Google Fonts when online.
