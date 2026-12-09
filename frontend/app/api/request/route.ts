import { NextResponse } from "next/server";
import { mkdir, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { randomBytes } from "node:crypto";
import { db, FILES_DIR } from "@/lib/trade/db";
import { enquiryRetryAfter, MAX_ENQUIRY_FILES, MAX_ENQUIRY_FILE_BYTES, readEnquiryForm } from "@/lib/trade/enquiry-request";

export const runtime = "nodejs";

const OK_EXT = /\.(xlsx?|csv|pdf|png|jpe?g|webp)$/i;

function validFile(name: string, bytes: Buffer) {
  const lower = name.toLowerCase();
  if (/\.pdf$/.test(lower)) return bytes.subarray(0, 5).toString() === "%PDF-";
  if (/\.png$/.test(lower)) return bytes.subarray(0, 8).equals(Buffer.from([137,80,78,71,13,10,26,10]));
  if (/\.jpe?g$/.test(lower)) return bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;
  if (/\.webp$/.test(lower)) return bytes.subarray(0, 4).toString() === "RIFF" && bytes.subarray(8, 12).toString() === "WEBP";
  if (/\.xlsx$/.test(lower)) return bytes.subarray(0, 4).equals(Buffer.from([0x50,0x4b,0x03,0x04]));
  if (/\.xls$/.test(lower)) return bytes.subarray(0, 8).equals(Buffer.from([0xd0,0xcf,0x11,0xe0,0xa1,0xb1,0x1a,0xe1]));
  if (/\.csv$/.test(lower)) return !bytes.includes(0);
  return false;
}

const s = (v: FormDataEntryValue | null, max = 2000) => (typeof v === "string" ? v.slice(0, max).trim() : "");

export async function POST(req: Request) {
  const d = db();
  const retryAfter = await enquiryRetryAfter(d);
  if (retryAfter !== null) {
    return NextResponse.json({ error: "Too many enquiries. Try again in a few minutes." }, {
      status: 429, headers: { "Retry-After": String(retryAfter), "Cache-Control": "no-store" },
    });
  }

  const parsed = await readEnquiryForm(req);
  if (!parsed.form) return NextResponse.json({ error: parsed.error }, { status: parsed.status });
  const fd = parsed.form;
  if (s(fd.get("website"))) return NextResponse.json({ ok: true, id: "CP-000000" }); // honeypot

  const subject = s(fd.get("subject"), 60);
  if (subject && subject !== "Buying request") {
    return NextResponse.json({ error: "This form accepts packaging quote requests." }, { status: 400 });
  }

  const email = s(fd.get("email"), 200);
  const required = ["firstName", "lastName", "company", "country", "message"].map((k) => s(fd.get(k)));
  if (required.some((v) => !v) || !/^\S+@\S+\.\S+$/.test(email)) {
    return NextResponse.json({ error: "Please fill in all required fields with a valid email." }, { status: 400 });
  }

  const dimensions = ["length", "width", "height"].map((axis) => fd.get(axis));
  const hasDimensions = dimensions.some((value) => value !== null);
  if (hasDimensions && !dimensions.every((value) => typeof value === "string" &&
    /^\d{1,5}$/.test(value) && Number(value) >= 1 && Number(value) <= 10000)) {
    return NextResponse.json({ error: "Enter all three box dimensions as whole millimetres between 1 and 10,000." }, { status: 400 });
  }
  const message = hasDimensions
    ? `Box design (L × W × H): ${dimensions.map(Number).join(" × ")} mm\n\n${required[4]}`
    : required[4];

  const id = `CP-${new Date().toISOString().slice(2, 10).replace(/-/g, "")}-${randomBytes(5).toString("hex").toUpperCase()}`;
  const files = fd.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
  if (files.length > MAX_ENQUIRY_FILES || files.some((file) => file.size > MAX_ENQUIRY_FILE_BYTES || !OK_EXT.test(file.name))) {
    return NextResponse.json({ error: "Attach up to 8 Excel, CSV, PDF or image files, 10 MB each." }, { status: 400 });
  }

  const attachments = [];
  for (const file of files) {
    const name = path.basename(file.name).replace(/[^\w.\- ]+/g, "_");
    const bytes = Buffer.from(await file.arrayBuffer());
    if (!validFile(name, bytes)) {
      return NextResponse.json({ error: `The file ${name} does not match its file type.` }, { status: 400 });
    }
    attachments.push({ name: `${randomBytes(4).toString("hex")}-${name}`, bytes });
  }

  const record = {
    id,
    receivedAt: new Date().toISOString(),
    subject: "Buying request",
    firstName: required[0], lastName: required[1], email, phone: "",
    company: required[2], country: required[3], city: s(fd.get("city"), 100),
    product: s(fd.get("product"), 120), quantity: s(fd.get("quantity"), 120),
    message, callback: false,
    attachments: attachments.map(({ name }) => `enquiries/${id}/${name}`),
  };

  const parent = path.join(FILES_DIR, "enquiries");
  const directory = path.join(parent, id);
  let directoryCreated = false;
  try {
    if (attachments.length) {
      await mkdir(parent, { recursive: true });
      await mkdir(directory, { mode: 0o700 });
      directoryCreated = true;
      for (const { name, bytes } of attachments) {
        await writeFile(path.join(directory, name), bytes, { flag: "wx", mode: 0o600 });
      }
    }
    d.transaction(() => {
      d.prepare(`INSERT INTO enquiries(id,received_at,subject,first_name,last_name,email,phone,company,country,product,quantity,message,callback,attachments)
        VALUES (@id,@received_at,@subject,@first_name,@last_name,@email,@phone,@company,@country,@product,@quantity,@message,@callback,@attachments)`).run({
        id, received_at: record.receivedAt, subject: record.subject || null, first_name: record.firstName, last_name: record.lastName,
        email, phone: record.phone || null, company: record.company, country: record.country,
        product: record.product || null, quantity: record.quantity || null, message: record.message,
        callback: record.callback ? 1 : 0, attachments: JSON.stringify(record.attachments),
      });
    })();
  } catch {
    if (directoryCreated) {
      await rm(directory, { recursive: true, force: true }).catch(() => {
        console.error("Could not clean up failed enquiry attachment directory", id);
      });
    }
    console.error("Could not save enquiry", id);
    return NextResponse.json({ error: "The enquiry could not be saved. Try again." }, { status: 500 });
  }

  return NextResponse.json({ ok: true, id });
}
