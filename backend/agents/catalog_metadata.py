"""Static agent names and descriptions. Operational counts come from service APIs."""

AGENT_METADATA = [
    {'id': 'supplier-discovery', 'name': 'Supplier Discovery', 'group': 'supplier', 'purpose': 'Find candidate manufacturers from approved sources.'},
    {'id': 'supplier-qualification', 'name': 'Supplier Qualification', 'group': 'supplier', 'purpose': 'Track evidence, certifications and export readiness.'},
    {'id': 'supplier-catalog', 'name': 'Supplier Catalog Intake', 'group': 'supplier', 'purpose': 'Prepare supplier files for operator review and import.'},
    {'id': 'supplier-stock', 'name': 'Supplier Stock Monitor', 'group': 'supplier', 'purpose': 'Surface expiring, low quantity and stale inventory.'},
    {'id': 'buyer-discovery', 'name': 'Buyer Discovery', 'group': 'buyer', 'purpose': 'Organize potential buyers by market and packaging needs.'},
    {'id': 'buyer-intent', 'name': 'Buyer Intent Signals', 'group': 'buyer', 'purpose': 'Summarize buyer interests and recorded RFQ activity.'},
    {'id': 'buyer-matching', 'name': 'Buyer Match Assistant', 'group': 'buyer', 'purpose': 'Preview explainable buyer to inventory matches.'},
    {'id': 'buyer-rfq', 'name': 'Buyer RFQ Triage', 'group': 'buyer', 'purpose': 'Group enquiries and suggest operator follow-up queues.'},
    {'id': 'ops-pricing', 'name': 'Pricing & Margin Guard', 'group': 'shared', 'purpose': 'Flag invalid rates, margin drift and quote anomalies.'},
    {'id': 'ops-compliance', 'name': 'Policy & Data Guard', 'group': 'shared', 'purpose': 'Review privacy, permissions and communication policy checks.'},
]
