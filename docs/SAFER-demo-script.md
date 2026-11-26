# SAFER live demo: presenter script (about 8 minutes)

Use this with `SAFER-demo.mp4`, or follow it to give the demo live.

## Before people arrive (5 minutes)

1. Open PowerShell in `C:\Users\manas\OneDrive\Apps\Responda`, run `.venv\Scripts\Activate.ps1`, then `python -m backend` and leave the window open.
2. Open a second PowerShell, `cd frontend`, then `npm run dev`.
3. Open http://localhost:5174 and go to **Events**. Delete any old events so numbering starts from #1.
4. Check that the OpenStreetMap streets load on the Operations page. If they don't, the Wi-Fi is blocking them; the demo still works.

## The demo

| # | Page | What you do | What you say |
|---|------|-------------|--------------|
| 1 | Events | Pick **Central Kerala flood week**, keep the defaults, press **Start event**. | "This is a simulated 7-day flood. Rain peaks on day 4, and road closures and field reports arrive during the week, just like a real flood." |
| 2 | Dashboard | Point at the KPI row, the taluk map and the stock ring. | "The GAT has already scored all 63 taluks from the rainfall. Pink is most severe. On the right is the stock in our 52 relief centres." |
| 3 | Risk Network | Click **Ernakulam**. | "The graph network learns how flooding in one district affects its neighbours. Opening a district shows its taluks and relief centres." |
| 4 | Operations | Read the proposed plan. Type your name, open **Approver inbox**, copy the passphrase, press **Approve**. | "No truck moves without a person approving. The passphrase is one-time; three wrong tries locks the plan." |
| 5 | Operations | Approve a few more waves until day 3. | "Each day has 4 dispatch waves." |
| 6 | Reports | Type: *600 people stranded in Paravur, need food and water urgently.* Submit. | "SAFER reads the report, finds the taluk and the number of people, and re-plans the next dispatch straight away." |
| 7 | Operations | Click a district, then a taluk. Turn on **Edit roads**, click a road to close it. | "A bridge has washed away. As soon as I close the road, a new plan routes around it." |
| 8 | Route Changes | Click the newest re-plan chip, then a row in **Changed Deliveries**. | "Blue is the new route, black dashes the old one, red the newly blocked road. You can see the extra minutes for every delivery." |
| 9 | Operations | Approve the remaining waves to the end of day 7. | "The week ends after 28 waves, each one approved by a person." |
| 10 | Decisions | Scroll the list. | "Every plan is recorded: why it was made, who approved it and when." |
| 11 | Metrics | Press **Run comparison** and wait about a minute. | "We replay the same week with 8 allocation methods. They all deliver about the same total, but SAFER keeps the worst-off district much better supplied. That fairness is our main result." |

## If someone asks

- **Is this real data?** The taluks, relief centres, roads and 2018 rainfall are real. The 2027 flood week is simulated so we can repeat it.
- **Does it only work for 2018?** No. Any new flood can be started from the Events page with its own rainfall and dates.
- **What if the internet is down?** Everything runs on the laptop. Only the street map tiles need the internet.

## Resetting after the demo

On **Events**, press **Restart** to replay the same week from day 1, or **Delete** to remove it.
