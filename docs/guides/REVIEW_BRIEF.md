# Review brief

> **Historical (moved here 2026-11-25).** This brief was written for an outside reviewer. Its run steps may be out of date; see [CLAUDE.md](../../CLAUDE.md) for the current commands.

Thanks for reviewing the Cardboard Package trading platform. Read [VISION.md](VISION.md) for what the business does, and the [README](../../README.md) to get it running (about 5 minutes). We need three things from you, in this order:

1. **Validate the vendors** against the product lines we sell.
2. **Validate every function** in the platform.
3. **Bring ideas** on how to make the whole process better.

Please send your findings back as one document (or spreadsheet) using the formats under each part.

---

## Part 1 · Validate the vendors

We sell 14 product lines in four families:

| Family | Product lines |
|---|---|
| Electronic Appliances | TV Box, Refrigerator, Air Conditioners, Laptop, Iron Box |
| Food & Beverages | Pizza, Fruit & Vegetable Crates, Liquid / Milk Box |
| Cartons | Ration Box, Shipping Box, Universal Carton |
| Paper Products | Paper Bag, Shopping Bag, Beverages (cup carriers and sleeves) |

The platform lists **31 Pakistani vendors** with the product lines we believe they make. You'll find them in:
- the console, under **Vendors** (filter by product line; each profile shows evidence and source links);
- `deliverables/Cardboard_Package_Vendors_and_Virtual_Inventory_2026-11-11.xlsx`, on the *Vendors*, *Coverage* and *Gaps & next steps* sheets.

**For each vendor, please check:**
- Is it a real, active company, and does the website work and belong to it?
- Does it actually make each product line we've mapped to it? Remove wrong mappings and add missing ones.
- Is it a manufacturer, or a trader/broker? Is it a box maker, or only a paper/board mill?
- Are the email, phone and address correct?
- Is there any evidence that it exports?
- Is it a realistic fit for export orders (capacity, quality, certifications)?

**Then look at the gaps.** These lines have few or no confirmed vendors:
- **Electronic appliance cartons** (TV, refrigerator, AC, laptop, iron box): none confirmed. The best lead is Roshan Packages Ltd. Who supplies Haier, Dawlance, PEL, Orient and TCL?
- **Liquid / milk boxes**: only Tetra Pak, which sells material to dairies rather than boxes we could trade.
- **Cup carriers and sleeves**: only small Lahore sellers.
- **Ration boxes**: only Jahangir Packages shows them explicitly.
- **Fruit and vegetable crates**: no vendor confirms a wax-coated option.

Please find and add vendors for these. Aim for **at least 3 credible vendors per product line**.

**Return format** (one row per vendor):

> Vendor · Verified (Yes / No / Partly) · Product lines confirmed · Lines to remove · Lines to add · Contact correct (Y/N + fix) · Manufacturer or trader · Export evidence · Notes and source links

Then add a list of **new vendors** with the same columns.

---

## Part 2 · Validate every function

Sign in once as **admin** and once as **sales**, and test as both. For each line below, record **Pass / Fail / Unclear**, what you did, what happened, and a screenshot for each failure.

### Access and roles
- [ ] Wrong password is refused; correct password signs you in; sign out works.
- [ ] Sales users cannot open *Pricing & Freight* or *Users* (they are redirected).
- [ ] Admin can add a user, change a role, deactivate a user and reset a password.

### Website (`/`)
- [ ] Every section renders on desktop and mobile; the hero video plays; *Watch the film* opens and plays.
- [ ] *Buy now* and *Sell now* pre-select the right subject in the contact form.
- [ ] Submitting the form, with and without an attachment, gives a reference number. Missing fields are rejected.

### List Upload
- [ ] *Supplier template* downloads, and its dropdowns and instructions make sense to a vendor.
- [ ] Upload a correct list: the check passes, then publish puts the lots into Inventory.
- [ ] Upload a list with mistakes (wrong product name, missing quantity, a 2nd-choice lot without a defect note, a duplicate SKU): each one is caught with a clear message.
- [ ] Enter some sizes in cm instead of mm. Today only values below 10 mm or above 3,000 mm are flagged, so a 134 cm carton typed as "134" passes. How should we catch this?
- [ ] Upload a blank template (example row only): it is refused with a clear message.
- [ ] *Take previous lots offline* replaces the vendor's old stock; unticking it keeps the old stock.
- [ ] Paste WhatsApp/email text as the raw file; raw and transformed files both download afterwards.

### Inventory
- [ ] Every filter works (search, vendor, family, product, choice, ply, location, status, minimum quantity).
- [ ] Choosing a port shows CFR prices. Spot-check one price by hand against *Pricing & Freight* → *Worked example*.
- [ ] The Pricing/Specs switch and *Export* work. The export matches what is on screen.

### Vendors and Buyers
- [ ] Add a vendor; edit its status, account manager and notes. As admin, block it: its lots go offline.
- [ ] Add a buyer with a contact; edit its port, interests and choice; add a second contact; log a purchase and an RFQ.
- [ ] Block a buyer as admin: it shows as held back in sendouts.

### Buyer Sendouts (the core flow)
- [ ] **Step 1 Listings:** search and filters work; choose one or several listings.
- [ ] **Step 2 Matched buyers:** do the scores and signals make sense? Is anyone matched who shouldn't be, or missing who should be there? Are blocked buyers, bounced contacts and the 7-day cap shown with reasons? Can buyers be un-ticked?
- [ ] **Step 3 Compose & review:** editing the subject or body and saving updates every email; options (price on/off, attachment, "picked for you", FOB/CFR, minimum lot) work; editing one email by hand keeps it; *Remove* drops a buyer; *Send test to me* writes a test email.
- [ ] **Step 4 Send:** sending creates one `.eml` per buyer in `data/outbox/`. Open a few:
  - Is the greeting right for the language (EN / DE / FR)?
  - Is the Excel list attached?
  - Are prices shown at the buyer's own port?
  - **Vendor names must not appear anywhere in the email or the attachment.**
- [ ] **Tracking:** the sendout is listed; *Log reply* records a note. Sending to the same buyer again within 7 days is held back.

### Pricing & Freight (admin)
- [ ] Change the FX rate, margin, a port rate and an inland rate: prices in Inventory and in new sendouts change to match.
- [ ] In the Excel deliverable, change the inputs on the *Assumptions* sheet: *Virtual Inventory* prices recalculate.

### Quality
- [ ] Is anything slow, confusing or broken? Are there any console errors in the browser?
- [ ] Do `npx tsc --noEmit`, `npx eslint .` and `npm run build` succeed on your machine? All three passed on ours on 2026-11-11.
- [ ] Does `npm run build && npm start` work? This production mode has not been tested end to end yet.

---

## Part 3 · Ideas to make the process better

We'd like your ideas, ranked by impact and effort. The questions below are starting points; anything else is welcome.

- **Vendor onboarding:** how do we get vendors to send stock in our format, keep it up to date, and confirm availability before we offer it? Should vendors upload themselves through a portal, WhatsApp or email?
- **Converting raw files:** today, turning a PDF, photo or WhatsApp message into our template is manual. How could we automate it while keeping a human check?
- **Pricing:** are our freight and margin assumptions realistic? How do we get live forwarder rates and keep the FX rate current? What about MOQs, partial containers and consolidation?
- **Quality and trust:** sampling, pre-shipment inspection, photos on request, and 1st/2nd choice grading standards.
- **Buyers:** where do we find real buyers abroad (by country and product line)? Is our matching fair, and what signals are missing?
- **Sendouts and follow-up:** structured bids per lot, reserving stock, turning a reply into a deal, reminders, and measuring what converts.
- **Payments and risk:** LC, advance or staged payments, buyer credit checks, and vendor payment terms.
- **Platform:** production hosting, a real database, real email sending with bounce handling, automated tests, and security.

**Return format:** one row per idea:

> Idea · Problem it solves · Impact (H/M/L) · Effort (H/M/L) · Suggested next step

---

Questions while you work? Note them in your findings document. Anything unclear is itself useful feedback.
