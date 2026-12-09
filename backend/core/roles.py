"""Console capabilities. The existing 'admin' database value denotes Super Admin."""
from typing import Literal

ConsoleRole = Literal['admin', 'supplier_manager', 'sales', 'finance']
SUPPLIER_REVIEW_ROLES = frozenset({'admin', 'supplier_manager'})
SUPPLIER_COST_ROLES = frozenset({'admin', 'finance'})
FINANCE_ROLES = frozenset({'admin', 'finance'})
BUYER_WORK_ROLES = frozenset({'admin', 'sales'})
BUYER_MATCH_ROLES = BUYER_WORK_ROLES | {'supplier_manager'}
