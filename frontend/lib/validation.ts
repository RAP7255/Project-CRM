import { z } from "zod";

const trimmed = z.string().trim();
const optionalText = trimmed.optional().transform((value) => (value || null));
const employeeId = z
  .string()
  .trim()
  .regex(/^(SUP|DIR|MGR|AGT)-\d{4}-\d{5}$/, "Use SUP/DIR/MGR/AGT-YYYY-NNNNN, e.g. AGT-2026-00001");

export const emailSchema = z.email("Enter a valid email address");
export const emailFieldSchema = z.object({ email: emailSchema });
export const loginIdentifierSchema = z
  .string()
  .trim()
  .min(3, "Enter your work email or full name")
  .max(255, "Email or full name is too long");
export const roleSchema = z.enum([
  "it_admin",
  "sales_director",
  "admin",
  "sales_manager",
  "sales_admin",
  "sales_representative",
]);

// Mirrors the backend policy used in production: 12+ characters and at least
// three of four character classes. Keeping the browser rule at production
// strength means a password that passes here is always accepted by the API.
export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_HINT = "Use 12+ characters with at least three of: uppercase, lowercase, numbers, symbols.";

const PASSWORD_CLASSES = [/[A-Z]/, /[a-z]/, /\d/, /[^A-Za-z0-9]/];

export const strongPassword = z
  .string()
  .min(PASSWORD_MIN_LENGTH, `Password must be at least ${PASSWORD_MIN_LENGTH} characters`)
  .max(128, "Password must be at most 128 characters")
  .refine(
    (value) => PASSWORD_CLASSES.filter((pattern) => pattern.test(value)).length >= 3,
    "Use at least three of: uppercase letters, lowercase letters, numbers, symbols",
  );

// Sign-in deliberately stays at 8 characters so older accounts can still reach
// the change-password flow instead of being blocked before they can fix it.
export const authFormSchema = z.object({
  email: loginIdentifierSchema,
  password: z.string().min(8, "Password must be at least 8 characters"),
});

export const profileFormSchema = z.object({
  full_name: trimmed.min(2, "Full name must be at least 2 characters").max(255),
  phone: trimmed.max(50).optional(),
  job_title: trimmed.max(120).optional(),
});

export const passwordChangeSchema = z
  .object({
    current_password: z.string().min(8, "Current password must be at least 8 characters"),
    new_password: strongPassword,
    confirm_password: z.string().min(8, "Confirm your new password"),
  })
  .refine((values) => values.new_password === values.confirm_password, {
    message: "The new passwords do not match",
    path: ["confirm_password"],
  });

export const acceptInviteSchema = z.object({
  password: strongPassword,
  confirm_password: z.string().min(8, "Confirm your password"),
  full_name: optionalText,
});

export const passwordResetRequestSchema = z.object({ email: emailSchema });

export const passwordResetSchema = z
  .object({
    new_password: strongPassword,
    confirm_password: z.string().min(8, "Confirm your new password"),
  })
  .refine((values) => values.new_password === values.confirm_password, {
    message: "The passwords do not match",
    path: ["confirm_password"],
  });

export const leadFormSchema = z.object({
  first_name: trimmed.min(1, "First name is required").max(100),
  last_name: trimmed.min(1, "Last name is required").max(100),
  email: z.union([emailSchema, z.literal("")]).optional(),
  phone: trimmed.max(50).optional(),
  source: trimmed.max(100).optional(),
  notes: trimmed.max(2000).optional(),
});

export const activityFormSchema = z.object({
  type: z.enum(["call", "email", "meeting", "whatsapp", "demo", "task", "follow_up", "note"]),
  visibility: z.enum(["shared", "private"]),
  subject: trimmed.min(1, "Subject is required").max(255),
  description: trimmed.max(4000).optional(),
  outcome: trimmed.max(120).optional(),
  pain_points: trimmed.max(2000).optional(),
  objections: trimmed.max(2000).optional(),
  budget_signal: trimmed.max(120).optional(),
  decision_maker: trimmed.max(255).optional(),
  next_action: trimmed.max(2000).optional(),
  follow_up_at: trimmed.optional(),
});

export const meetingSummarySchema = z.object({
  transcript: trimmed.min(20, "Paste at least a few sentences from the call").max(20000),
  lead_id: trimmed.optional(),
  opportunity_id: trimmed.optional(),
  task_due_at: trimmed.optional(),
  create_tasks: z.boolean(),
});

export const userCreateSchema = z.object({
  email: emailSchema,
  full_name: trimmed.min(2, "Full name must be at least 2 characters"),
  password: strongPassword,
  role: roleSchema,
  employee_id: z.union([employeeId, z.literal("")]).optional(),
  team_id: trimmed.optional(),
  manager_id: trimmed.optional(),
  territory_id: trimmed.optional(),
  job_title: trimmed.max(120).optional(),
  phone: trimmed.max(50).optional(),
  hire_date: trimmed.optional(),
});

export const userUpdateSchema = z.object({
  full_name: trimmed.min(2, "Full name must be at least 2 characters"),
  role: roleSchema,
  employee_id: z.union([employeeId, z.literal("")]).optional(),
  team_id: trimmed.optional(),
  manager_id: trimmed.optional(),
  territory_id: trimmed.optional(),
  job_title: trimmed.max(120).optional(),
  phone: trimmed.max(50).optional(),
  hire_date: trimmed.optional(),
});

export const inviteFormSchema = z.object({
  email: emailSchema,
  full_name: trimmed.min(2, "Full name must be at least 2 characters"),
  role: roleSchema,
  team_id: trimmed.optional(),
  manager_id: trimmed.optional(),
  territory_id: trimmed.optional(),
});

export const teamFormSchema = z.object({
  name: trimmed.min(2, "Team name must be at least 2 characters"),
  department: trimmed.max(120).optional(),
  description: trimmed.max(1000).optional(),
  manager_id: trimmed.optional(),
});

export const territoryFormSchema = z.object({
  name: trimmed.min(2, "Territory name must be at least 2 characters"),
  region: trimmed.max(120).optional(),
  description: trimmed.max(1000).optional(),
});

export function validateOrReport<T>(schema: z.ZodType<T>, values: Record<string, unknown>):
  | { ok: true; data: T }
  | { ok: false; error: string } {
  const result = schema.safeParse(values);
  if (result.success) return { ok: true, data: result.data };
  const error = result.error.issues
    .map((issue) => `${issue.path.join(".") || "Form"}: ${issue.message}`)
    .join(" · ");
  return { ok: false, error };
}
