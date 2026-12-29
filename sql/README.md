# PostgreSQL setup

Run these commands from the project folder in PowerShell. They require PostgreSQL and its `psql` command. Use a database account permitted to create databases. Replace `postgres` with your account name if needed.

```powershell
psql -U postgres -d postgres -f sql/00_create_database.sql
psql -U postgres -d ev_charging -f sql/01_schema.sql
psql -U postgres -d ev_charging -f sql/02_sample_data.sql
psql -U postgres -d ev_charging -f sql/03_indexes.sql
psql -U postgres -d ev_charging -f sql/04_validation.sql
```

Run each command once, in order, and stop if it reports an error. The scripts assume a fresh database and do not delete existing data.

## Expected validation results

| Table | Rows |
|---|---:|
| ev_users | 8 |
| stations | 6 |
| charging_points | 12 |
| reservations | 20 |
| charging_sessions | 12 |

Reservation counts should be 5 booked, 3 cancelled and 12 completed. The three violation queries should return zero rows.

## Recording a completed booking

Change the reservation status and insert its session in the same transaction. The deferred checks run at commit. A session must fit within its reserved hour.

The sample dates are fixed. Adjust dates in new bookings as needed for your demonstration. Timestamps represent Bengaluru local time.
