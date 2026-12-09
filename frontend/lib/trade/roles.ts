export const roleLabels = {
  admin: "Super Admin",
  supplier_manager: "Supplier Manager",
  sales: "Sales",
  finance: "Finance",
} as const;

export type ConsoleRole = keyof typeof roleLabels;

export const consoleHome = {
  admin: "/console",
  supplier_manager: "/console/verification/suppliers",
  sales: "/console/buyers",
  finance: "/console/inventory",
} satisfies Record<ConsoleRole, string>;

const allowedRoles = {
  admin: ["admin"],
  supplierReview: ["admin", "supplier_manager"],
  supplierCosts: ["admin", "finance"],
  finance: ["admin", "finance"],
  buyerAccess: ["admin", "supplier_manager"],
  buyerDocumentReview: ["admin", "supplier_manager"],
  buyerWork: ["admin", "sales"],
  buyerConversation: ["admin", "sales", "supplier_manager"],
  inventory: ["admin", "sales", "finance"],
} satisfies Record<string, ConsoleRole[]>;

export type Capability = keyof typeof allowedRoles;

export function permits(role: ConsoleRole, capability: Capability) {
  return (allowedRoles[capability] as readonly ConsoleRole[]).includes(role);
}
