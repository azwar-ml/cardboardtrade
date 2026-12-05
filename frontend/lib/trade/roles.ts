export const roleLabels = {
  admin: "Super Admin",
  supplier_manager: "Supplier Manager",
  sales: "Sales",
  finance: "Finance",
} as const;

export type ConsoleRole = keyof typeof roleLabels;

const allowedRoles = {
  admin: ["admin"],
  supplierReview: ["admin", "supplier_manager"],
  supplierCosts: ["admin", "finance"],
  buyerWork: ["admin", "sales"],
  buyerConversation: ["admin", "sales", "supplier_manager"],
  inventory: ["admin", "sales", "finance"],
} satisfies Record<string, ConsoleRole[]>;

export type Capability = keyof typeof allowedRoles;

export function permits(role: ConsoleRole, capability: Capability) {
  return (allowedRoles[capability] as readonly ConsoleRole[]).includes(role);
}
