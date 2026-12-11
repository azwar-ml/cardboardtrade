import { revalidatePath } from "next/cache";
import { db } from "@/lib/trade/db";
import { roleLabels } from "@/lib/trade/roles";
import { requireUser } from "@/lib/trade/auth";
import { redirect } from "next/navigation";
import { recordVersion, saveLegacy } from "@/lib/trade/legacy-actions";
import { PageHead, Panel, Pill, Td, Th, fmtDate } from "@/components/console/ui";

export const metadata = { title: "Users" };

async function addUser(fd: FormData) {
  "use server";
  await requireUser("admin");
  const field = (name: string) => String(fd.get(name) ?? "").trim();
  const name = field("name");
  const error = await saveLegacy("users", {name, email:field("email"), role:field("role"),
    initials:(field("initials") || name.split(" ").map(word => word[0]).join("")).slice(0,3).toUpperCase(),
    password:fd.get("password")});
  revalidatePath("/console/admin/users");
  redirect(`/console/admin/users?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}
async function updateUser(id: number, version: string, fd: FormData) {
  "use server";
  await requireUser("admin");
  const error = await saveLegacy(`users/${id}`,{version,role:fd.get("role"),active:fd.get("active")==="on",
    password:fd.get("password") || null});
  revalidatePath("/console/admin/users");
  redirect(`/console/admin/users?${error ? "saveError=" + encodeURIComponent(error) : "saved=1"}`);
}

export default async function Users({searchParams}: {searchParams: Promise<{saveError?: string; saved?: string}>}) {
  const me = await requireUser("admin");
  const users = db().prepare("SELECT id, name, email, initials, role, active, created_at, password_hash FROM users ORDER BY role, name").all() as { id: number; name: string; email: string; initials: string; role: string; active: number; created_at: string; password_hash: string }[];
  const {saveError,saved} = await searchParams;
  return (
    <>
      {saveError && <p role="alert" className="mb-4 rounded-[6px] bg-[#fbe6e1] px-4 py-3 text-sm text-[#a12d16]">{saveError}</p>}{saved && <p role="status" className="mb-4 rounded-[6px] bg-[#e6f2ea] px-4 py-3 text-sm text-[#1f6b3a]">Account saved.</p>}
      <PageHead title="Users & Roles" sub="Manage Super Admin, Supplier Manager, Sales and Finance accounts." />
      <Panel className="mb-6 overflow-x-auto">
        <table className="w-full"><thead><tr><Th>Name</Th><Th>Email</Th><Th>Initials</Th><Th>Role</Th><Th>Active</Th><Th>New password</Th><Th>Since</Th><Th></Th></tr></thead>
          <tbody>{users.map((u) => (
            <tr key={u.id}>
              <Td className="font-medium">{u.name}{u.id === me.id && <span className="ml-2"><Pill tone="muted">you</Pill></span>}</Td><Td>{u.email}</Td><Td>{u.initials}</Td>
              <Td colSpan={4} className="!p-0">
                <form action={updateUser.bind(null,u.id,recordVersion([u.role,u.active,u.password_hash]))} className="flex items-center gap-3 px-3 py-2">
                  <input type="hidden" name="id" value={u.id} />
                  <select name="role" defaultValue={u.role} className="field !min-h-[34px] !w-28 !py-1 text-sm">{Object.entries(roleLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
                  <input type="checkbox" name="active" defaultChecked={!!u.active} className="size-4 accent-accent" aria-label="Active" />
                  <input name="password" type="password" placeholder="leave blank" minLength={8} className="field !min-h-[34px] !w-40 !py-1 text-sm" />
                  <span className="text-sm text-stone">{fmtDate(u.created_at)}</span>
                  <button className="text-sm underline">Save</button>
                </form>
              </Td>
            </tr>))}</tbody></table>
      </Panel>
      <Panel className="p-5">
        <p className="font-medium">Add a user</p>
        <form action={addUser} className="mt-3 grid gap-3 md:grid-cols-6">
          <input name="name" required placeholder="Full name" className="field md:col-span-2" /><input name="email" type="email" required placeholder="Email" className="field md:col-span-2" />
          <input name="initials" placeholder="Initials" className="field" />
          <select name="role" className="field">{Object.entries(roleLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
          <input name="password" type="password" required minLength={8} placeholder="Password (8+ chars)" className="field md:col-span-2" />
          <button className="btn btn-ink md:col-span-1">Add user</button>
        </form>
      </Panel>
    </>
  );
}
