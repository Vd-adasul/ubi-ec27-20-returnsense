# ReturnSense Marketplace — Seller Standards Policy (v1.0)

**Effective Date:** January 2027  
**Applies To:** All active marketplace sellers, fulfillment partners, and Category Management / Seller Quality teams.  
**Governance Note:** Automated dissatisfaction analytics and AI-drafted improvement notices are decision-support tools only. No formal notice may be marked **Issued** without explicit approval from a Category Manager (logged in `audit_log`).

---

## 1. Delivery & Logistics Standards

### POL-LOG-01 — On-Time Delivery SLA
- **Requirement:** Sellers and their selected shipping partners must deliver at least **85%** of eligible orders on or before `order_estimated_delivery_date` (late-delivery rate ≤ **15%**).
- **Severity:** High (when volume ≥ 20 eligible orders).
- **Remediation:** Review carrier SLAs, shorten dispatch handling time, and switch unreliable regional routes.

### POL-LOG-02 — Order Non-Delivery & Lost Shipments
- **Requirement:** Confirmed orders marked as shipped or delivered must reach the customer. Repeated customer reports of non-delivery or "marked delivered but not received" require carrier investigation within **2 business days**.
- **Severity:** Critical.
- **Remediation:** Open a carrier trace, issue replacement or refund within SLA, and audit proof-of-delivery procedures.

### POL-LOG-03 — Shipment Tracking Transparency
- **Requirement:** Valid tracking codes must be provided within **24 hours** of carrier handoff and reflect shipment updates without prolonged stagnation (> 5 business days without movement).
- **Severity:** Medium.
- **Remediation:** Validate label-generation integration with carriers and proactively notify customers of delays.

### POL-LOG-04 — Carrier Handling & Transit Integrity
- **Requirement:** Shipments must reach the correct destination address without preventable transit damage. Forced customer pickup at carrier depots (when home delivery was paid) must be tracked and escalated to the carrier.
- **Severity:** Medium–High.
- **Remediation:** Escalate recurring carrier complaints, verify address labels before dispatch, and reinforce outer shipping cartons.

---

## 2. Product Quality & Accuracy Standards

### POL-PQ-01 — Physical Integrity & Damage-Free Delivery
- **Requirement:** Products must arrive free from cracks, scratches, broken components, or structural damage. For electronics and displays (`display_damage`), screen protection standards are mandatory.
- **Severity:** High.
- **Remediation:** Perform pre-dispatch visual QA, add protective cushioning for fragile items, and review supplier defect batches.

### POL-PQ-02 — Functional & Hardware Reliability
- **Requirement:** All items must perform their intended function out of the box and pass basic functional/hardware reliability expectations (`functional_failure`, `hardware_failure`).
- **Severity:** High.
- **Remediation:** Audit supplier QA testing, pull recurring defective SKUs from listing temporarily, and honor warranty exchanges promptly.

### POL-PQ-03 — Complete Order & Component Verification
- **Requirement:** Every order must include all purchased units, accessories, cables, manuals, and mounting hardware (`missing_component`).
- **Severity:** High.
- **Remediation:** Implement pick-and-pack barcode/weight verification before sealing cartons.

### POL-PQ-04 — Order Accuracy (Right Product, Variant & Spec)
- **Requirement:** The delivered item must match the ordered SKU, color, size, voltage, and model (`wrong_product`, `not_as_described`).
- **Severity:** High.
- **Remediation:** Standardize warehouse SKU labeling and run double-check scans for multi-variant products.

### POL-PQ-05 — Material Quality Expectations
- **Requirement:** Product materials and workmanship must meet reasonable marketplace durability standards commensurate with the listing price (`poor_material_quality`).
- **Severity:** Medium.
- **Remediation:** Re-evaluate supplier materials, update listings transparently, and monitor low-review rates by SKU.

---

## 3. Seller Behaviour, Listing & Documentation Standards

### POL-SB-01 — Accurate & Complete Product Listings
- **Requirement:** Listings must show accurate photographs, dimensions, materials, compatibility details, and what is included in the box (`inaccurate_listing`).
- **Severity:** High.
- **Remediation:** Audit and correct misleading titles/images/specs within **5 business days** of notice.

### POL-SB-02 — Seller Communication & Response SLA
- **Requirement:** Sellers must respond to customer messages, defect reports, and exchange inquiries within **2 business days** (`seller_unresponsive`).
- **Severity:** High.
- **Remediation:** Assign a dedicated customer-response owner and monitor unanswered message queues daily.

### POL-SB-03 — Customer Service, Exchanges & Refunds
- **Requirement:** Support interactions must be courteous, clear, and solution-oriented. Approved exchanges, cancellations, and refunds must be initiated within **5 business days** (`poor_customer_service`).
- **Severity:** High.
- **Remediation:** Streamline return/exchange authorization workflows and coach support staff on resolution SLAs.

### POL-SB-04 — Adequate Protective Packaging
- **Requirement:** Sellers must pack items with sufficient internal cushioning (bubble wrap, foam, void fill) suited to item fragility (`inadequate_packaging`).
- **Severity:** Medium–High.
- **Remediation:** Upgrade packaging SOPs by product fragility class; distinguish seller-caused packing faults from carrier transit abuse.

### POL-SB-05 — Fulfillment, Stock & Fiscal Documentation
- **Requirement:** Sellers must maintain accurate live inventory, dispatch orders within the promised handling window (`incorrect_order_handling`), and issue accurate fiscal invoices (`nota fiscal`) and warranty documents (`documentation_issue`).
- **Severity:** High.
- **Remediation:** Sync inventory feeds automatically, verify order-separation counts, and automate invoice generation.

---

## 4. Governance & Improvement Notice Approval

### POL-GOV-01 — Evidence-Backed Notice Standard
- Every Seller Improvement Notice must cite at least **3 supporting review records** (where available), state independent operational metrics (`low_review_rate`, `late_delivery_rate`), respect **minimum-volume rules** (≥ 20 orders & ≥ 15 scored reviews before flagging), and reference the applicable policy clause(s).

### POL-GOV-02 — Human-in-the-Loop Approval Gate
- AI agents may only create notices in **`draft`** or **`pending_approval`** state.
- Only an authorized **Category Manager (`approver` role)** may approve, reject, or mark a notice as **`issued`** (simulated).
- Every approval, rejection, and status change is recorded immutably in `audit_log` with user ID, role, timestamp, and reason.
