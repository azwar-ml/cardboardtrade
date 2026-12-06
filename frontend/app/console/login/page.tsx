import { redirect } from "next/navigation";

export default function ConsoleLogin() {
  redirect("/login?account=staff");
}
