// All copy for the landing page lives here so the business team can edit it in one place.
// Lines marked "CONFIRM" are commercial promises — check them with the business before going live.

export const site = {
  name: "Cardboard Package",
  email: "trade@cardboardpackage.com",
  address: "Lahore, Pakistan", // CONFIRM: full office address
  tagline: "Corrugated cartons, custom boxes and paper packaging for export.",
};

export const nav = [
  { href: "/#contact", label: "Request a quote" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#products", label: "Products" },
  { href: "/#export", label: "Export" },
  { href: "/#faq", label: "FAQ" },
];

export const hero = {
  eyebrow: "Lahore, Pakistan · Export packaging trade",
  title: "Cardboard packaging for your business.",
  body: "Request a quote for corrugated cartons, custom boxes or paper packaging delivered to your business.",
};

export const promise = [
  { value: "Lahore", label: "our export office" },
  { value: "1", label: "trade counterparty" },
  { value: "Door to door", label: "delivery terms in your quote" },
];

export const modern = {
  eyebrow: "Why us",
  title: "Packaging built around your requirements",
  body: "Send a specification or tell us how you plan to use the packaging. We’ll work through the details with you before preparing your quote.",
  points: [
    { title: "A clear offer based on your requirements", body: "Share your dimensions, quantities and destination so we can prepare an offer." },
    { title: "Fits the way you already work", body: "Send the requirements and attach a spreadsheet, PDF or reference photo through the enquiry form." },
    { title: "Delivery terms agreed up front", body: "Your offer sets out final delivery, included services and payment terms." },
  ],
};

export const comparison = {
  title: "Our solution? A frictionless experience",
  without: {
    label: "The old way",
    items: [
      "Repeated calls and emails to confirm specifications",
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
      "One account manager for questions and delivery updates",
      "Delivery and any additional services specified in your offer",
    ],
  },
};

export const quoteSteps = [
  { title: "Tell us what you need", body: "Send the box type, dimensions, material, printing, quantity and delivery address." },
  { title: "Review your quote", body: "Your written quote sets out the price, lead time, payment and delivery terms." },
  { title: "Coordinate delivery", body: "Your account manager handles questions, documents and delivery updates." },
];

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
    { title: "Uses verified freight", body: "Your quote sets out the delivery terms and how long the price is valid." },
  ],
};

export const exportLanes = {
  eyebrow: "Export",
  title: "Export delivery to your warehouse",
  body: "We quote delivery to a named location in the Gulf, United States or European Union under DAP, DPU or DDP. The route, included services and responsibilities are confirmed in the written offer.",
  regions: [
    { name: "Gulf (GCC)", ports: "Jebel Ali · Dammam · Doha" },
    { name: "European Union", ports: "Rotterdam · Hamburg" },
    { name: "United States", ports: "New York · Houston" },
  ],
};

export const faqs = [
  { q: "What packaging can I order?", a: "Corrugated cartons from 3 to 7 ply, appliance and electronics boxes, food and beverage packaging, fruit and vegetable crates, and kraft paper bags. Ask about standard or custom sizes and printing." },
  { q: "What should I include in my enquiry?", a: "Send your dimensions, material, quantity, delivery address and target delivery date. You can attach specifications or reference photos." },
  { q: "When will I receive my quote?", a: "Timing depends on the specifications, availability and freight. Include your target delivery date when you send your enquiry." },
  { q: "What is included in the price?", a: "Your written offer sets out the price, included services and any costs you are responsible for under the delivery term." },
];

export const countries = [
  "Pakistan", "United Arab Emirates", "Saudi Arabia", "Qatar", "Oman", "Kuwait", "Bahrain", "United Kingdom", "Germany",
  "Netherlands", "France", "Italy", "Spain", "Poland", "Belgium", "Sweden", "United States", "Canada", "Australia",
  "Malaysia", "Sri Lanka", "Bangladesh", "Kenya", "South Africa", "Nigeria", "Egypt", "Turkey", "Other",
];
