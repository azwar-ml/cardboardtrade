// All copy for the landing page lives here so the business team can edit it in one place.
// Lines marked "CONFIRM" are commercial promises — check them with the business before going live.

export const site = {
  name: "Cardboard Package",
  email: "trade@cardboardpackage.com", // CONFIRM: inbox for buy/sell requests
  address: "Lahore, Pakistan", // CONFIRM: full office address
  tagline: "Your export partner for sourcing and selling cardboard packaging.",
};

export const nav = [
  { href: "/catalog", label: "Catalog" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#products", label: "Products" },
  { href: "/#export", label: "Export" },
  { href: "/#faq", label: "FAQ" },
];

export const hero = {
  eyebrow: "Lahore, Pakistan · Export packaging trade",
  title: "Buy and sell cardboard effortlessly.",
  body: "Cardboard Package sources from verified Pakistani manufacturers and prepares door-to-door offers for buyers in the Gulf, United States and European Union.",
};

export const promise = [
  { value: "Pakistan", label: "verified manufacturers" },
  { value: "1", label: "trade counterparty" },
  { value: "Door to door", label: "delivery terms in your quote" },
];

export const modern = {
  eyebrow: "Why us",
  title: "Packaging trade needs a modern touch",
  body: "Pakistan has hundreds of capable corrugated and paper mills, but finding the right one for an export order still runs on phone calls and guesswork. From our base in Lahore, we combine years on the factory floor with structured matching to make it simple.",
  points: [
    { title: "A clear offer based on your requirements", body: "Tell us what you need once. We go to the vendors, compare price, capacity and lead time, and come back with one clear offer." },
    { title: "Fits the way you already work", body: "Send the requirements and attach a spreadsheet, PDF or reference photo through the enquiry form." },
    { title: "Delivery terms agreed up front", body: "Your offer sets out final delivery, included services and payment terms." },
  ],
};

export const comparison = {
  title: "Our solution? A frictionless experience",
  without: {
    label: "The old way",
    items: [
      "Weeks of calls, emails and sample couriers with mills you’ve never met",
      "Prices that change after you place the order",
      "Inconsistent board quality, GSM and print between batches",
      "You arrange inspection, freight, customs and payment yourself",
    ],
  },
  with: {
    label: "With Cardboard Package",
    items: [
      "One enquiry with specs and supporting files",
      "A written offer after stock, specifications and freight are confirmed",
      "Verified vendors across Pakistan through a single partner",
      "Delivery and any additional services specified in your offer",
    ],
  },
};

export type Side = "buyer" | "seller";

export const sides: Record<Side, {
  tab: string; title: string; body: string; cta: string;
  benefits: { title: string; body: string }[];
  steps: { title: string; body: string }[];
}> = {
  buyer: {
    tab: "I’m buying",
    title: "Find the packaging you need, when you need it",
    body: "Importers, brands, distributors and manufacturers abroad use us to source export-grade cartons and paper packaging without flying to Pakistan.",
    cta: "Request a quote",
    benefits: [
      { title: "Quote after review", body: "Timing depends on the specification, stock checks and a verified freight quote." },
      { title: "Agreed payment terms", body: "Review payment terms in the written offer before placing an order." },
      { title: "Verified vendors", body: "We review company and manufacturing evidence before approving Pakistani suppliers." },
      { title: "Door-to-door quotes", body: "Quotes use DAP, DPU or DDP to the named delivery location, as agreed for the shipment." },
    ],
    steps: [
      { title: "Share your requirement", body: "Include box type, size, ply, GSM, print and quantity. Add a reference photo if it helps explain the spec." },
      { title: "We match it to vendor capacity", body: "Our sales team checks your specification against reviewed supplier stock and confirms any outstanding details." },
      { title: "Review the quote", body: "Review the price, lead time, delivery terms and any inspection or handling included." },
    ],
  },
  seller: {
    tab: "I’m selling",
    title: "Sell packaging abroad, without the legwork",
    body: "We buy from verified corrugated box, carton and paper bag manufacturers in Pakistan.",
    cta: "Sell now",
    benefits: [
      { title: "Access to export enquiries", body: "Share the products and quantities you have available for export orders." },
      { title: "One trade counterparty", body: "Cardboard Package buys from you under the agreed purchase and payment terms." },
      { title: "Agreed pickup and paperwork", body: "Your order specifies pickup arrangements, freight responsibilities and the documents needed." },
      { title: "Confidential supplier information", body: "We keep your identity and supplier prices internal. We disclose factory or origin details where customs, banking or product requirements call for them." },
    ],
    steps: [
      { title: "Share your inventory and capacity", body: "Share a stock list or catalog in Excel, CSV or PDF, with any relevant capacity details." },
      { title: "We match it with export demand", body: "Our sales team reviews your availability against requirements from buyers in the Gulf, United States and European Union." },
      { title: "Approve the order", body: "Agree the specifications, quantity, inspection, pickup and payment terms before confirming the order." },
    ],
  },
};

export type ProductItem = { name: string; icon: string; spec: string };
export type ProductFamily = { id: string; name: string; blurb: string; image: string; items: ProductItem[] };

export const productFamilies: ProductFamily[] = [
  {
    id: "electronics",
    name: "Electronic Appliances",
    blurb: "Heavy-duty 5 and 7-ply cartons with inserts, built to survive container stacking and last-mile drops.",
    image: "/img/products/Carton.png",
    items: [
      { name: "TV Box", icon: "tv", spec: "5–7 ply · up to 85″" },
      { name: "Refrigerator", icon: "fridge", spec: "7 ply · full-height" },
      { name: "Air Conditioners", icon: "ac", spec: "Indoor & outdoor units" },
      { name: "Laptop", icon: "laptop", spec: "E-flute · printed" },
      { name: "Iron Box", icon: "iron", spec: "3 ply · retail print" },
    ],
  },
  {
    id: "food",
    name: "Food & Beverages",
    blurb: "Food-safe board, ventilated crates and moisture-resistant liquid packaging for growers and food brands.",
    image: "/img/products/product_p_4_1.jpg",
    items: [
      { name: "Pizza", icon: "pizza", spec: "E & B flute · 6–16″" },
      { name: "Fruit & Vegetable Crates", icon: "crate", spec: "Ventilated · wax option" },
      { name: "Liquid / Milk Box", icon: "milk", spec: "Coated · bulk & retail" },
    ],
  },
  {
    id: "cartons",
    name: "Cartons",
    blurb: "The workhorses of export — regular slotted cartons in every size, plain or printed, from 3 to 7 ply.",
    image: "/img/products/Ration_Box.png",
    items: [
      { name: "Ration Box", icon: "ration", spec: "3–5 ply · bulk" },
      { name: "Shipping Box", icon: "shipping", spec: "3–10 kg rated" },
      { name: "Universal Carton", icon: "carton", spec: "RSC · any size" },
    ],
  },
  {
    id: "paper",
    name: "Paper Products",
    blurb: "Kraft and white paper bags for retail, food service and beverages — plastic-free and fully printable.",
    image: "/img/products/product_k_6_1.png",
    items: [
      { name: "Paper Bag", icon: "paperbag", spec: "Kraft · flat or SOS" },
      { name: "Shopping Bag", icon: "shoppingbag", spec: "Twisted rope handle" },
      { name: "Beverages", icon: "cup", spec: "Cup carriers & sleeves" },
    ],
  },
];

export const smart = {
  eyebrow: "Quote requirements",
  title: "What to send with your enquiry",
  body: "Include packaging specifications, quantity and delivery location so our team can review availability and freight.",
  points: [
    { title: "Compares packaging specifications", body: "We review box type, dimensions, ply, flute, GSM and print from your enquiry and supported files." },
    { title: "Uses current stock evidence", body: "We use verified stock and check availability and lead time before quoting." },
    { title: "Uses verified freight", body: "Your quote reflects documented product and delivery costs and states its validity." },
  ],
};

export const exportLanes = {
  eyebrow: "Export",
  title: "From Pakistani mills to your warehouse",
  body: "We quote delivery to a named location in the Gulf, United States or European Union under DAP, DPU or DDP. The route, included services and responsibilities are confirmed in the written offer.",
  regions: [
    { name: "Gulf (GCC)", ports: "Jebel Ali · Dammam · Doha" },
    { name: "European Union", ports: "Rotterdam · Hamburg" },
    { name: "United States", ports: "New York · Houston" },
  ],
};

export const faqs = [
  { q: "Why was Cardboard Package created?", a: "Buyers abroad struggle to find reliable packaging mills in Pakistan, and good mills struggle to reach export buyers. We match enquiries to verified Pakistani suppliers and act as the commercial counterparty." },
  { q: "Are there any additional fees?", a: "Your written offer states the price, included services and any costs you are responsible for under the agreed delivery term." },
  { q: "Do I need to register?", a: "You can send an enquiry without an account. Suppliers who use the portal register after an invitation." },
  { q: "How fast can a deal be done?", a: "Quote timing depends on the specification, stock availability and verified freight. Share your target delivery date in your enquiry." },
  { q: "Is this a marketplace?", a: "You can browse selected stock in the catalog and request a quote from Cardboard Package. Our sales team reviews each enquiry privately." },
  { q: "Are you an agent?", a: "Cardboard Package is your direct counterparty. Buyers buy from us and suppliers sell to us." },
  { q: "How do you check quality?", a: "We review supplier evidence and confirm specifications when quoting. Check the written offer for the inspection scope agreed for your order." },
  { q: "What can you supply?", a: "Corrugated cartons from 3 to 7 ply, appliance and electronics boxes, food and beverage packaging, fruit and vegetable crates, and kraft paper bags. Plain or printed, in standard or custom sizes." },
];

export const subjects = ["Buying request", "Selling request", "General inquiry"] as const;

export const countries = [
  "Pakistan", "United Arab Emirates", "Saudi Arabia", "Qatar", "Oman", "Kuwait", "Bahrain", "United Kingdom", "Germany",
  "Netherlands", "France", "Italy", "Spain", "Poland", "Belgium", "Sweden", "United States", "Canada", "Australia",
  "Malaysia", "Sri Lanka", "Bangladesh", "Kenya", "South Africa", "Nigeria", "Egypt", "Turkey", "Other",
];
