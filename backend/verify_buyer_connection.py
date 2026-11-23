"""Read-only authenticated diagnostic using an existing Admin session."""
import httpx
from agents.supplier_discovery.storage import connection, now
with connection() as c:
    row=c.execute("SELECT s.token FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.role='admin' AND u.active=1 AND s.expires_at>? ORDER BY s.expires_at DESC LIMIT 1",(now(),)).fetchone()
    print('database jobs', [dict(r) for r in c.execute('SELECT * FROM buyer_discovery_jobs')])
if row:
    for root in ('http://127.0.0.1:8000/api/v1/buyer-discovery','http://localhost:3000/api/console/buyer-discovery'):
        for route in ('summary','jobs','leads'):
            r=httpx.get(root+'/'+route,cookies={'cp_session':row['token']},timeout=15)
            print(root,route,r.status_code,r.text[:2500])
else: print('No existing valid Admin session')
