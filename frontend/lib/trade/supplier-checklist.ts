export type SupplierChecklist = {
  required: boolean;
  status: string;
  submitted: boolean;
  approved: boolean;
  documents_approved: boolean;
  blockers: string[];
  company_reason: string | null;
  documents: {
    id: string;
    label: string;
    hint: string;
    required: boolean;
    record_id: number | null;
    revision_id: number | null;
    decision: string | null;
    reason: string | null;
  }[];
};
