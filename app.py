import math
import re
import textwrap
import time
from datetime import datetime
import streamlit as st
from PIL import Image
from google import genai
from fpdf import FPDF

# --- Page Setup ---
st.set_page_config(
    page_title="AI Furniture & Quotation App",
    page_icon="🚪",
    layout="centered"
)

# --- Safe Secret Reader ---
def get_secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default

# --- 1. Private Password Lock ---
def check_password():
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if st.session_state.authenticated:
        return True

    st.title("🔒 Private Furniture Designer")
    pwd = st.text_input("Apna Password daalein:", type="password")
    correct_pwd = str(get_secret("APP_PASSWORD", "1234"))

    if st.button("Unlock App", use_container_width=True):
        if pwd == correct_pwd:
            st.session_state.authenticated = True
            st.rerun()
        else:
            st.error("❌ Galat password! Dobara try karein.")
    return False

if not check_password():
    st.stop()

# --- Session State Init ---
for key in ["ai_design_text", "prompt_ext_1", "prompt_ext_2", "prompt_interior"]:
    if key not in st.session_state:
        st.session_state[key] = ""

# --- 2. Accurate Sheet Estimator (8x4 ft standard sheet = 32 sq ft) ---
def calculate_sheets(
    width_ft, height_ft, depth_in, furniture_type,
    num_shelves=2, num_drawers=2, open_sides=0
):
    W = width_ft
    H = height_ft
    D = depth_in / 12.0
    front_area = W * H
    wastage_board = 1.12
    wastage_mica = 1.08

    ply_label = "19mm Board/Ply"
    back_label = "Back/Drawer Ply (6/12mm)"
    note = "Standard 8x4 ft (32 sq.ft) sheet aur ~12% cutting wastage par aadharit andaza hai."
    breakdown = []

    if furniture_type in [
        "Frame Almirah (Bina Box / Cemented Diwar)",
        "Sliding Frame Almirah (Bina Box / Track)"
    ]:
        is_sliding = "Sliding" in furniture_type
        shutter_sq = front_area * (1.08 if is_sliding else 1.0)
        frame_width_ft = 0.45 if is_sliding else 0.42  # ~5 inch chaukhat/fascia patti
        frame_sq = 2 * (W + H) * frame_width_ft
        drawer_19_sq = num_drawers * 3.5
        drawer_12_sq = num_drawers * 3.0

        ply_19 = ((shutter_sq + frame_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (drawer_12_sq * 1.08) / 32.0 if num_drawers > 0 else 0.0
        # Bahar sirf shutter + frame ki patti dikhti hai
        visible_frame_front = 2 * (W + H) * 0.17
        outer_mica = ((shutter_sq + visible_frame_front + (num_drawers * 1.5)) * 1.10) / 32.0
        # Andar sirf darwazon ke piche + drawers (agar hon)
        inner_mica = ((shutter_sq + (num_drawers * 4.5)) * 1.10) / 32.0

        back_label = "Drawer Ply (12mm)" if num_drawers > 0 else "Back Ply (Diwar hai)"
        note = (
            "Bina Box (Frame Almirah) mein peeche pakki diwar aur cement shelves "
            "maani gayi hain, isliye board aur mica kaafi kam lagta hai. Chaukhat ke "
            "liye lakdi (marandi/sal/teak) patti bhi use ho sakti hai."
        )
        breakdown = [
            f"Shutters (Darwaze): {shutter_sq:.1f} sq.ft",
            f"Outer Frame/Patti: {frame_sq:.1f} sq.ft",
            f"Drawers (19mm/12mm): {drawer_19_sq:.1f} / {drawer_12_sq:.1f} sq.ft",
            "Back Ply: 0 sq.ft (cemented diwar ke liye)",
            "Inner Mica: Sirf shutters ke andar (cement shelves bina mica)"
        ]

    elif furniture_type in [
        "Sliding Wardrobe (Box Almirah)",
        "Normal Hinged Almirah (Box - Darwaze wali)",
        "L-Shape Corner Wardrobe (Box)",
        "Wardrobe + Dressing Table"
    ]:
        is_sliding = "Sliding" in furniture_type
        is_corner = "Corner" in furniture_type

        outer_verts = 2
        inner_verts = max(0, math.ceil(W / 3.0) - 1)
        total_verts = outer_verts + inner_verts

        vert_sq = total_verts * H * D
        horiz_sq = (2 + num_shelves) * W * D
        corner_extra = (vert_sq + horiz_sq) * (0.12 if is_corner else 0.0)
        shutter_sq = front_area * (1.08 if is_sliding else 1.0)
        drawer_19_sq = num_drawers * 3.5
        drawer_12_sq = num_drawers * 3.0

        body_ply = ((vert_sq + horiz_sq + corner_extra + drawer_19_sq) * wastage_board) / 32.0
        shutter_ply = (shutter_sq * wastage_board) / 32.0
        ply_19 = body_ply + shutter_ply

        back_ply = ((front_area * 1.05) + (drawer_12_sq * 1.08)) / 32.0
        outer_mica = ((shutter_sq + (open_sides * H * D)) * 1.10) / 32.0

        # Inner mica = sirf andar ki dikhne wali sathen (outer wall facing sides minus)
        outer_verts_in = 2 * H * D
        inner_verts_in = inner_verts * 2 * H * D
        top_bot_in = 2 * W * D
        shelves_in = num_shelves * 2 * W * D
        inner_sq = (
            outer_verts_in + inner_verts_in + top_bot_in + shelves_in
            + corner_extra + front_area + shutter_sq + (num_drawers * 4.5)
        )
        inner_mica = (inner_sq * wastage_mica) / 32.0

        note = (
            f"Box Almirah breakdown -> Body 19mm: ~{body_ply:.1f} sheets, "
            f"Shutters 19mm: ~{shutter_ply:.1f} sheets."
        )
        breakdown = [
            f"Verticals ({total_verts} khade patte): {vert_sq:.1f} sq.ft",
            f"Top + Bottom + {num_shelves} Shelves: {horiz_sq:.1f} sq.ft",
            f"Shutters: {shutter_sq:.1f} sq.ft | Drawers ({num_drawers}): {drawer_19_sq:.1f} sq.ft (19mm)",
            f"Back Ply: {front_area:.1f} sq.ft + Drawer box ({drawer_12_sq:.1f} sq.ft)",
            f"Outer Mica: Shutters + {open_sides} khuli side ({open_sides * H * D:.1f} sq.ft)",
            f"Inner Mica total (wastage se pehle): {inner_sq:.1f} sq.ft"
        ]

    elif furniture_type == "Double Bed (Box / Drawer wala)":
        # Yahan W = bed width (6 ft), H = bed length (6.5 ft), D = box height (15-18 in)
        box_h = D
        top_platform = W * H
        outer_sides = 2 * (W + H) * box_h
        internal_ribs = (W + H + (1.5 * W)) * box_h
        headboard_sq = W * 2.5
        drawer_19_sq = num_drawers * 5.0
        drawer_12_sq = num_drawers * 8.0

        ply_19 = ((top_platform + outer_sides + internal_ribs + headboard_sq + drawer_19_sq) * 1.14) / 32.0
        back_ply = ((top_platform + drawer_12_sq) * 1.08) / 32.0
        outer_mica = ((headboard_sq + outer_sides + drawer_19_sq) * 1.12) / 32.0
        inner_sq = (top_platform * 2) + outer_sides + (internal_ribs * 2) + (num_drawers * 6.0)
        inner_mica = (inner_sq * 1.05) / 32.0

        back_label = "Bottom/Drawer Ply (12mm)"
        note = (
            "Double Bed ke liye: Chaudai = Width (e.g. 6 ft), Unchai = Length (e.g. 6.5 ft), "
            "Gehrai = Box Height (e.g. 16 inch) daalein."
        )
        breakdown = [
            f"Top Platform: {top_platform:.1f} sq.ft | Headboard (~2.5 ft): {headboard_sq:.1f} sq.ft",
            f"Outer Side Aprons: {outer_sides:.1f} sq.ft | Inside Partitions: {internal_ribs:.1f} sq.ft",
            f"Drawers ({num_drawers}): {drawer_19_sq:.1f} sq.ft (19mm) + {drawer_12_sq:.1f} sq.ft (12mm)",
            f"12mm Bottom Ply: {top_platform:.1f} sq.ft"
        ]

    elif furniture_type == "Kitchen (Modular / Full Box)":
        # W = running length (ft), H = combined height (base + wall e.g. 4.75 ft), D = base depth (in)
        base_h = min(H, 2.75)
        wall_h = max(0.0, H - base_h)
        wall_d = 1.0  # 12 inch depth for wall cabinets
        verts = max(2, math.ceil(W / 2.5) + 1)

        base_vert = verts * base_h * D
        base_horiz = (1.8 + (num_shelves * 0.4)) * W * D
        wall_vert = verts * wall_h * wall_d if wall_h > 0 else 0.0
        wall_horiz = (2.0 + (num_shelves * 0.5)) * W * wall_d if wall_h > 0 else 0.0
        shutter_sq = W * (base_h + wall_h)
        drawer_19_sq = num_drawers * 4.0

        total_19_sq = base_vert + base_horiz + wall_vert + wall_horiz + shutter_sq + drawer_19_sq
        ply_19 = (total_19_sq * wastage_board) / 32.0
        back_ply = (W * (base_h + wall_h) * 1.06) / 32.0
        outer_mica = ((shutter_sq + (open_sides * (base_h * D + wall_h * wall_d))) * 1.12) / 32.0
        inner_sq = (
            shutter_sq + (W * (base_h + wall_h))
            + ((base_vert + wall_vert) * 1.6)
            + ((base_horiz + wall_horiz) * 1.7)
            + (num_drawers * 5.0)
        )
        inner_mica = (inner_sq * wastage_mica) / 32.0

        ply_label = "19mm BWP/Marine Ply"
        note = (
            "Kitchen mein Chaudai = running length (e.g. 10 ft), Unchai = Base + Wall mila kar "
            "(e.g. 4.75 ft), Gehrai = Base depth (22 in) daalein. BWP 710 Marine Ply use karein."
        )
        breakdown = [
            f"Base Box (~{base_h:.2f} ft high × {depth_in}\" deep): {base_vert + base_horiz:.1f} sq.ft",
            f"Wall Box (~{wall_h:.2f} ft high × 12\" deep): {wall_vert + wall_horiz:.1f} sq.ft",
            f"Shutters: {shutter_sq:.1f} sq.ft | Drawers/Baskets front ({num_drawers}): {drawer_19_sq:.1f} sq.ft"
        ]

    elif furniture_type == "Kitchen Box / Base Cabinets (Sirf Box / Granite ke Niche)":
        verts = max(2, math.ceil(W / 2.5) + 1)
        vert_sq = verts * H * D
        horiz_sq = (1.1 + (num_shelves * 0.6)) * W * D  # top granite slab hai isliye kam
        shutter_sq = W * H
        drawer_19_sq = num_drawers * 4.0

        ply_19 = ((vert_sq + horiz_sq + shutter_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (W * H * 1.05) / 32.0
        outer_mica = ((shutter_sq + (open_sides * H * D)) * 1.12) / 32.0
        inner_sq = shutter_sq + (W * H) + (vert_sq * 1.6) + (horiz_sq * 1.7) + (num_drawers * 5.0)
        inner_mica = (inner_sq * wastage_mica) / 32.0

        ply_label = "19mm BWP/Marine Ply"
        note = "Granite platform pehle se hai maan kar sirf niche ke box aur shutters ka hisaab."
        breakdown = [
            f"Verticals ({verts}): {vert_sq:.1f} sq.ft | Bottom + Shelves: {horiz_sq:.1f} sq.ft",
            f"Shutters: {shutter_sq:.1f} sq.ft | Drawers ({num_drawers}): {drawer_19_sq:.1f} sq.ft"
        ]

    elif furniture_type == "Sofa (Wooden Frame / Diwan)":
        # W = sofa length (6 ft), H = seat depth (2.5 ft), D = seat/base height (16 in)
        seat_sq = W * H
        back_frame_sq = W * 2.2
        arms_sq = 2 * H * 1.8
        base_walls_sq = 2 * (W + H) * D
        ply_19 = ((seat_sq + back_frame_sq + arms_sq + base_walls_sq) * 1.10) / 32.0
        back_ply = (seat_sq * 1.05) / 32.0
        outer_mica = ((base_walls_sq + arms_sq) * 1.08) / 32.0
        inner_mica = (seat_sq * 1.05) / 32.0

        note = (
            "Sofa mein plywood/board kam lagta hai. Main kharcha Solid Wood frame (Teak/Sal/Marandi), "
            "Foam, Fabric/Leatherette aur Polish ka alag se jodein."
        )
        breakdown = [
            f"Seat Base + Back: {seat_sq + back_frame_sq:.1f} sq.ft",
            f"Armrest + Diwan Base: {arms_sq + base_walls_sq:.1f} sq.ft",
            "Note: Solid wood frame, foam aur kapda is ginti mein shamil nahi hai."
        ]

    elif furniture_type == "Mandir / Pooja Unit":
        use_d = min(D, 1.35)
        vert_sq = 2 * H * use_d
        horiz_sq = (2 + num_shelves) * W * use_d
        shutter_sq = W * min(H * 0.4, 2.0)  # lower cabinet + small doors
        drawer_19_sq = num_drawers * 3.0
        ply_19 = ((vert_sq + horiz_sq + shutter_sq + drawer_19_sq) * 1.15) / 32.0
        back_ply = (front_area * 1.08) / 32.0
        outer_mica = (((shutter_sq + (open_sides * H * use_d) + (front_area * 0.25)) * 1.12) / 32.0)
        inner_mica = ((front_area + vert_sq + horiz_sq + (num_drawers * 3.5)) * 1.10) / 32.0

        note = "CNC jaali, ghanti/dome carving ya profile LED ka kharcha alag se add karein."
        breakdown = [
            f"Side Panels & Shelves (depth ~{use_d * 12:.0f}\"): {vert_sq + horiz_sq:.1f} sq.ft",
            f"Lower Cabinet/Doors: {shutter_sq:.1f} sq.ft | Drawers: {drawer_19_sq:.1f} sq.ft",
            f"Back Panel / Jaali area: {front_area:.1f} sq.ft"
        ]

    elif furniture_type == "TV Unit / Wall Panel":
        console_h = 1.4
        console_d = min(D, 1.33)
        panel_sq = front_area
        console_sq = (W * console_d * 2) + (3 * console_h * console_d) + (W * console_h)
        drawer_19_sq = num_drawers * 3.5

        ply_19 = ((panel_sq * 0.90 + console_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = ((panel_sq * 0.40) + (num_drawers * 2.5)) / 32.0
        outer_mica = ((panel_sq * 1.10) + (W * console_h * 0.5)) / 32.0
        inner_mica = ((console_sq * 0.85) + (num_drawers * 4.5)) / 32.0

        note = "Fluted/WPC louvers alag se khareede jaate hain; unke panel count alag se check karein."
        breakdown = [
            f"Wall Back Paneling: {panel_sq * 0.90:.1f} sq.ft (framing samet)",
            f"Lower Console Box: {console_sq:.1f} sq.ft | Drawers: {drawer_19_sq:.1f} sq.ft"
        ]

    elif furniture_type == "Study Table + Bookshelf":
        table_sq = W * D
        shelf_d = 0.85  # ~10 inch bookshelf depth
        verts = max(2, math.ceil(W / 2.5))
        shelf_sq = (verts * (H * 0.5) * shelf_d) + (num_shelves * W * shelf_d)
        legs_sq = 2 * 2.5 * D
        drawer_19_sq = num_drawers * 3.5

        ply_19 = ((table_sq + shelf_sq + legs_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (W * (H * 0.5) * 1.05) / 32.0
        outer_mica = ((table_sq + legs_sq + (open_sides * H * shelf_d)) * 1.12) / 32.0
        inner_mica = ((shelf_sq * 1.6) + (num_drawers * 4.0)) / 32.0

        breakdown = [
            f"Table Top + Side Legs: {table_sq + legs_sq:.1f} sq.ft",
            f"Upper Bookshelf (~10\" deep): {shelf_sq:.1f} sq.ft | Drawers: {drawer_19_sq:.1f} sq.ft"
        ]

    else:  # Custom
        verts = max(2, math.ceil(W / 3.0) + 1)
        vert_sq = verts * H * D
        horiz_sq = (2 + num_shelves) * W * D
        shutter_sq = front_area * 0.85
        drawer_19_sq = num_drawers * 3.5

        ply_19 = ((vert_sq + horiz_sq + shutter_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (front_area * 1.05) / 32.0
        outer_mica = ((shutter_sq + (open_sides * H * D)) * 1.10) / 32.0
        inner_mica = ((front_area + vert_sq + horiz_sq + (num_drawers * 4.0)) * 1.08) / 32.0
        note = "Custom item ke liye general box formula lagaya gaya hai; design ke hisaab se sheets kam/zyada ho sakti hain."
        breakdown = [
            f"Verticals ({verts}): {vert_sq:.1f} sq.ft | Horizontals: {horiz_sq:.1f} sq.ft",
            f"Front / Shutters (~85%): {shutter_sq:.1f} sq.ft | Drawers: {drawer_19_sq:.1f} sq.ft"
        ]

    return {
        "ply_19": ply_19,
        "back_ply": back_ply,
        "outer_mica": outer_mica,
        "inner_mica": inner_mica,
        "ply_label": ply_label,
        "back_label": back_label,
        "note": note,
        "breakdown": breakdown,
    }

# --- 3. Gemini Call with Auto-Retry (503 / 429 Fix) ---
def call_gemini_with_retry(client, models_to_try, contents, status_box, max_retries=3):
    last_error = None
    for model_name in models_to_try:
        for attempt in range(max_retries):
            try:
                status_box.info(f"⏳ AI diwar scan kar raha hai... (Model: {model_name}, Try {attempt + 1}/{max_retries})")
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents
                )
                status_box.empty()
                return response, model_name
            except Exception as e:
                last_error = e
                err_str = str(e).upper()
                is_temp = any(x in err_str for x in ["503", "UNAVAILABLE", "429", "OVERLOADED", "RESOURCE_EXHAUSTED"])
                if is_temp and attempt < max_retries - 1:
                    wait_sec = 2 * (attempt + 1)
                    status_box.warning(f"⚠️ Server busy hai (503/429). {wait_sec} sec mein dobara try kar rahe hain...")
                    time.sleep(wait_sec)
                    continue
                elif is_temp:
                    break
                else:
                    # 404/400 jaisi permanent error -> next backup model try karo
                    break
    status_box.empty()
    raise last_error

# --- 4. PDF Quotation Generator ---
def safe_text(text):
    cleaned = str(text).replace("₹", "Rs.").replace("–", "-").replace("—", "-")
    return cleaned.encode("latin-1", "replace").decode("latin-1")

def create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_name, style_theme,
    width_ft, height_ft, depth_in, total_sqft, work_mode,
    rate_per_sqft, base_amount, extra_hardware, total_amount, extra_notes
):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

    # Header Box
    pdf.set_fill_color(30, 58, 95)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(
        0, 14,
        safe_text(shop_name if shop_name else "CUSTOM FURNITURE & WOODWORK"),
        ln=True, align="C", fill=True
    )

    if shop_phone:
        pdf.set_font("Helvetica", "", 11)
        pdf.cell(0, 8, safe_text(f"Contact: {shop_phone}"), ln=True, align="C", fill=True)

    pdf.ln(8)
    pdf.set_text_color(0, 0, 0)

    # Title & Date
    today_str = datetime.now().strftime("%d-%m-%Y")
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(100, 8, "QUOTATION / ESTIMATE", ln=False)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Date: {today_str}", ln=True, align="R")

    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(6)

    # Customer Details
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(38, 8, "Customer Name:", ln=False)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, safe_text(customer_name if customer_name else "Valued Customer"), ln=True)
    pdf.ln(4)

    # Work Details Section
    pdf.set_fill_color(240, 244, 248)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 9, "  Work Specifications", ln=True, fill=True)
    pdf.ln(2)

    details = [
        ("Work / Item", furniture_name),
        ("Design Style", style_theme),
        ("Dimensions", f"{width_ft} ft (W) x {height_ft} ft (H) | Depth/Height: {depth_in} inch"),
        ("Total Front Area", f"{total_sqft} Sq. Ft."),
        ("Work Type", work_mode),
    ]

    for label, val in details:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(45, 8, f"  {label}:", ln=False)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 8, safe_text(val), ln=True)

    if extra_notes:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(45, 8, "  Special Notes:", ln=False)
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 8, safe_text(extra_notes))

    pdf.ln(6)

    # Cost Breakdown Table
    pdf.set_fill_color(30, 58, 95)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(120, 10, "  Description", border=1, fill=True)
    pdf.cell(70, 10, "Amount (Rs.)  ", border=1, ln=True, align="R", fill=True)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(120, 10, safe_text(f"  {total_sqft} Sq. Ft. x Rs. {rate_per_sqft} / Sq. Ft."), border=1)
    pdf.cell(70, 10, f"Rs. {base_amount:,}  ", border=1, ln=True, align="R")

    if extra_hardware > 0:
        pdf.cell(120, 10, "  Extra Hardware / Mirror / LED Lights", border=1)
        pdf.cell(70, 10, f"Rs. {extra_hardware:,}  ", border=1, ln=True, align="R")

    pdf.set_fill_color(230, 240, 230)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(120, 12, "  TOTAL ESTIMATE", border=1, fill=True)
    pdf.cell(70, 12, f"Rs. {total_amount:,}  ", border=1, ln=True, align="R", fill=True)

    pdf.ln(10)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.multi_cell(
        0, 6,
        "Note: Yeh ek andazan estimate hai. Final site measurement, laminate selection, ya design mein badlav hone par final bill thoda upar-niche ho sakta hai."
    )

    return bytes(pdf.output())

# --- 5. Sidebar Settings ---
with st.sidebar:
    st.header("⚙️ Settings")
    api_key = get_secret("GEMINI_API_KEY", "")
    if not api_key:
        api_key = st.text_input("Gemini API Key daalein:", type="password")
        st.caption("Free API key aistudio.google.com se milti hai.")
    else:
        st.success("✅ API Key Connected")

    st.divider()
    st.subheader("🤖 AI Model Setting")
    primary_model = st.text_input("Main Model", value="gemini-3.5-flash-lite")
    backup_model = st.text_input(
        "Backup Model (Optional)",
        placeholder="Agar AI Studio mein koi aur Flash model dikhe",
        help="503 busy aane par app pehle main model 3 baar retry karega, fir agar yeh bhara hai toh is par switch karega."
    )

    st.divider()
    st.subheader("🪧 PDF Header Details")
    shop_name = st.text_input("Aapka / Shop ka Naam", value="Custom Furniture & Woodwork")
    shop_phone = st.text_input("Mobile Number (PDF ke liye)", placeholder="Jaise: 98XXXXXXXX")

    st.divider()
    if st.button("🔒 App Lock Karein"):
        st.session_state.authenticated = False
        for k in ["ai_design_text", "prompt_ext_1", "prompt_ext_2", "prompt_interior"]:
            st.session_state[k] = ""
        st.rerun()

# --- 6. Main App UI ---
st.title("🚪 AI Wall Designer & Quotation")
st.caption("Photo daalein -> Sahi Sheet Estimate, PDF Quotation, aur 3 Alag 3D Prompts (2 Bahar + 1 Andar) paayein")

uploaded_file = st.file_uploader(
    "📸 Diwar / Kamre ki Photo Upload karein (JPG / PNG / WEBP)",
    type=["jpg", "jpeg", "png", "webp"]
)
st.caption("*Tip: Samsung/iPhone ki `.heic` photo sidha upload na ho toh uska Screenshot ya JPG save karke upload karein.*")

image = None
if uploaded_file:
    try:
        image = Image.open(uploaded_file).convert("RGB")
        st.image(image, caption="Uploaded Diwar", use_container_width=True)
    except Exception as img_err:
        st.error(f"Photo khulne mein error: {img_err}")

st.subheader("📏 1. Kya Banana Hai aur Size Daalein")

FURNITURE_OPTIONS = [
    "Frame Almirah (Bina Box / Cemented Diwar)",
    "Sliding Frame Almirah (Bina Box / Track)",
    "Normal Hinged Almirah (Box - Darwaze wali)",
    "Sliding Wardrobe (Box Almirah)",
    "L-Shape Corner Wardrobe (Box)",
    "Wardrobe + Dressing Table",
    "TV Unit / Wall Panel",
    "Double Bed (Box / Drawer wala)",
    "Sofa (Wooden Frame / Diwan)",
    "Kitchen (Modular / Full Box)",
    "Kitchen Box / Base Cabinets (Sirf Box / Granite ke Niche)",
    "Mandir / Pooja Unit",
    "Study Table + Bookshelf",
    "Custom (Apna Naam Khud Likhein)"
]

furniture_type = st.selectbox("Kya banana hai?", FURNITURE_OPTIONS)

if furniture_type == "Custom (Apna Naam Khud Likhein)":
    custom_name = st.text_input(
        "Custom Furniture ka Naam Likhein:",
        placeholder="Jaise: Shoe Rack, Crockery Unit, Shop Counter, Partition..."
    )
    furniture_name = custom_name.strip() if custom_name.strip() else "Custom Furniture"
else:
    furniture_name = furniture_type

# Contextual size guidance
if "Double Bed" in furniture_type:
    st.caption("ℹ️ **Bed Naap Tip:** Chaudai = Width (e.g. 6 ft), Unchai = Length (e.g. 6.5 ft), Gehrai = Box Height (e.g. 16 inch).")
elif "Kitchen" in furniture_type:
    st.caption("ℹ️ **Kitchen Naap Tip:** Chaudai = Running length (ft), Unchai = Cabinet height (e.g. Base 2.75 ft ya Base+Wall 4.75 ft).")
elif "Sofa" in furniture_type:
    st.caption("ℹ️ **Sofa Naap Tip:** Chaudai = Sofa length (e.g. 6 ft), Unchai = Seat depth (e.g. 2.5 ft), Gehrai = Seat height (e.g. 16 inch).")

col1, col2, col3 = st.columns(3)
with col1:
    width_ft = st.number_input("Chaudai (Feet)", min_value=1.0, max_value=40.0, value=5.0, step=0.5)
with col2:
    height_ft = st.number_input("Unchai / Length (Feet)", min_value=1.0, max_value=15.0, value=5.0, step=0.5)
with col3:
    depth_in = st.number_input("Gehrai / Box Ht (Inch)", min_value=6, max_value=36, value=22, step=1)

total_sqft = round(width_ft * height_ft, 2)
st.info(f"📐 Total Front / Plan Area: **{total_sqft} Sq. Ft.** ({width_ft} ft × {height_ft} ft)")

# Smart defaults for shelves/drawers based on selected type
default_drawers = 0 if "Bina Box" in furniture_type else 2
default_shelves = 0 if "Bina Box" in furniture_type else max(1, int(height_ft / 1.8) - 1)

with st.expander("⚙️ Andar ki Ginti Badlein (Drawers / Shelves / Khuli Side)"):
    e1, e2, e3 = st.columns(3)
    with e1:
        num_shelves = st.number_input("Ply Shelves (Bina Box mein 0)", min_value=0, max_value=15, value=default_shelves, step=1)
    with e2:
        num_drawers = st.number_input("Drawers (Droj)", min_value=0, max_value=16, value=default_drawers, step=1)
    with e3:
        open_sides = st.selectbox(
            "Khuli Outer Side",
            options=[0, 1, 2],
            format_func=lambda x: f"{x} Side Khuli" if x > 0 else "0 (Diwar ke andar)"
        )

style_theme = st.selectbox(
    "Design Style / Look (Option 1 ke liye)",
    [
        "Modern Matte (White + Wooden Teak)",
        "Luxury Glossy Acrylic / Laminate",
        "Fluted Panel + Warm LED Lights",
        "Simple & Budget-Friendly Classic",
        "Dark Grey + Walnut Wood",
        "Traditional Carved Wood / Mandir Finish"
    ]
)

extra_notes = st.text_area(
    "Koi khaas zaroorat? (Optional)",
    placeholder="Jaise: 3 drawer chahiye, upar loft banana hai, side mein open shelf, cement ki diwar par sirf darwaze, cylinder ya switchboard bachana hai..."
)

# --- 7. Material Estimate Section ---
st.divider()
st.subheader("🪵 2. Andazan Material Estimate (8x4 ft Sheets)")

est = calculate_sheets(
    width_ft, height_ft, depth_in, furniture_type,
    num_shelves=num_shelves, num_drawers=num_drawers, open_sides=open_sides
)

def fmt_buy(val):
    if val <= 0:
        return "Zaroorat nahi"
    return f"Khareedein: {math.ceil(val)}"

m1, m2, m3, m4 = st.columns(4)
m1.metric(est["ply_label"], f"{est['ply_19']:.1f} Sh", fmt_buy(est["ply_19"]), delta_color="off")
m2.metric(est["back_label"], f"{est['back_ply']:.1f} Sh", fmt_buy(est["back_ply"]), delta_color="off")
m3.metric("Outer Mica", f"{est['outer_mica']:.1f} Sh", fmt_buy(est["outer_mica"]), delta_color="off")
m4.metric("Inner Mica", f"{est['inner_mica']:.1f} Sh", fmt_buy(est["inner_mica"]), delta_color="off")

st.caption(f"*{est['note']}*")

with st.expander("📐 Calculation Ka Hisaab Dekhein (Sq. Ft. Breakdown)"):
    for line in est["breakdown"]:
        st.write(f"• {line}")

# --- 8. Rate & Quotation Calculator ---
st.divider()
st.subheader("💰 3. Customer Rate & Quotation Calculator")

customer_name = st.text_input("Customer ka Naam (Optional)", placeholder="Jaise: Sharma Ji")

work_mode = st.radio(
    "Kaam ka Type Chunein:",
    ["With Material (Per Sq. Ft.)", "Sirf Labour / Majdoori (Per Sq. Ft.)"],
    horizontal=True
)

r1, r2 = st.columns(2)
with r1:
    default_rate = 1450 if "With Material" in work_mode else 350
    rate_per_sqft = st.number_input("Rate (₹ per Sq. Ft.)", min_value=50, max_value=10000, value=default_rate, step=50)
with r2:
    extra_hardware = st.number_input("Extra Hardware / Mirror / LED / Wood (₹)", min_value=0, max_value=500000, value=0, step=500)

base_amount = int(total_sqft * rate_per_sqft)
total_amount = base_amount + extra_hardware

st.success(f"💵 **Total Estimate: ₹{total_amount:,}**  (Area: {total_sqft} sq.ft × ₹{rate_per_sqft} + Extra ₹{extra_hardware:,})")

pdf_bytes = create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_name, style_theme,
    width_ft, height_ft, depth_in, total_sqft, work_mode,
    rate_per_sqft, base_amount, extra_hardware, total_amount, extra_notes
)

safe_cust_name = customer_name.strip().replace(" ", "_") if customer_name.strip() else "Customer"
pdf_filename = f"Quotation_{safe_cust_name}_{datetime.now().strftime('%d%m%Y')}.pdf"

st.download_button(
    label="📄 PDF Quotation Download Karein",
    data=pdf_bytes,
    file_name=pdf_filename,
    mime="application/pdf",
    use_container_width=True
)

greeting = f"Namaste {customer_name.strip()}," if customer_name.strip() else "Namaste,"
whatsapp_text = f"""{greeting}
Aapke kaam ka estimate niche diya gaya hai:

• Kaam: {furniture_name}
• Size: {width_ft} ft x {height_ft} ft ({total_sqft} Sq. Ft.) | Gehrai/Box Ht: {depth_in} inch
• Type: {work_mode}
• Rate: ₹{rate_per_sqft} / Sq. Ft.
• Basic Amount: ₹{base_amount:,}
• Extra (Hardware/LED/Mirror/Wood): ₹{extra_hardware:,}
-----------------------------
*Total Estimate: ₹{total_amount:,}*

(Note: Final measurement aur design changes ke hisaab se rate thoda upar-niche ho sakta hai.)"""

with st.expander("📋 WhatsApp par bhejne ke liye Text Copy karein"):
    st.code(whatsapp_text, language=None)

# --- 9. AI Design Generator (3 Separate Prompts: 2 Exterior + 1 Interior) ---
st.divider()
st.subheader("✨ 4. AI Design Ideas + 3 Alag 3D Prompts (Free Tareeka)")

if st.button("✨ Design Plan + 3 Alag 3D Prompts Banayein", type="primary", use_container_width=True):
    if image is None:
        st.warning("⚠️ Pehle upar diwar ki photo upload karein.")
    elif not api_key:
        st.warning("⚠️ Left side menu (Sidebar) mein apni Free Gemini API Key daalein.")
    else:
        status_box = st.empty()
        try:
            client = genai.Client(api_key=api_key)
            models_to_try = [primary_model.strip()]
            if backup_model.strip():
                models_to_try.append(backup_model.strip())

            ai_prompt = f"""
Tum ek expert Indian Furniture & Interior Designer aur Master Carpenter ho.
Uploaded diwar ki photo ko dhyan se dekho (cemented niche/aala, fixed shelves, khidki, darwaza, switchboard, gas cylinder/clutter, floor aur wall color sab notice karo).

Customer ki Details:
- Item: {furniture_name}
- Size: {width_ft} ft chaudai x {height_ft} ft unchai/length x {depth_in} inch gehrai/box height
- Shelves: {num_shelves} ply shelves | Drawers (droj): {num_drawers} | Khuli side: {open_sides}
- Style (Option 1): {style_theme}
- Khaas zaroorat: {extra_notes if extra_notes else 'Koi extra note nahi'}

In 3 sections mein saaf aur practical jawaab do (aasaan Hinglish mein):

### 1. Is Diwar ke Liye Best Design Idea
Photo ke hisaab se batayein ki yahan {furniture_name} kaise best fit hoga. Agar photo mein cemented shelves pehle se hain aur user ne Bina Box (Frame) chuna hai, toh chaukhat aur darwaze lagane ki practical tip do. Switchboard, corner ya niche ke saaman ka dhyaan kaise rakhein.

### 2. Andar ka Structure (Shelves, Drawers & Layout)
Andar kitne inch/feet par shelves, {num_drawers} drawers (droj), hanging rod ya storage compartment honge—exact batwara batao.

### 3. Color, Mica & Hardware Tips
Diwar aur floor ke hisaab se 2 badhiya laminate/finish combinations aur sahi hinges/channels/track tips do.

Aakhir mein bilkul EXACT niche diye gaye 3 markers ke beech 3 ALAG photorealistic English prompts likho (quotes ya extra heading mat daalna, har prompt self-contained ho taaki user use original diwar photo ke saath Gemini mein alag-alag paste kar sake):

<<<PROMPT_EXT_1>>>
(Exterior Design Option 1 - Closed View in {style_theme}: Write a detailed photorealistic English prompt keeping the exact original wall, room lighting, floor, and surrounding walls completely unchanged while installing the {furniture_name} cleanly ({width_ft} ft x {height_ft} ft x {depth_in} inches) with doors/shutters closed and removing clutter in front of it.)
<<<END_EXT_1>>>

<<<PROMPT_EXT_2>>>
(Exterior Design Option 2 - Different Color / Pattern Look: Write a second detailed photorealistic English prompt on the exact same original wall, keeping room, floor, and walls unchanged, showing the same {furniture_name} from outside in a DIFFERENT attractive trendy laminate/woodgrain/fluted/warm-LED style so the customer can compare 2 designs.)
<<<END_EXT_2>>>

<<<PROMPT_INTERIOR>>>
(Interior Structure View - Doors Wide Open / Cutaway: Write a detailed photorealistic English prompt showing the exact same {furniture_name} installed on the same original wall, BUT with ALL shutters/doors wide open or removed so the complete internal structure is clearly visible—explicitly detailing the {num_shelves} shelves, {num_drawers} drawers (some partially pulled out), partitions, hanging rod / loft / storage compartments, exact wood/white interior laminate, and soft warm cabinet lighting.)
<<<END_INTERIOR>>>
"""

            response, used_model = call_gemini_with_retry(
                client, models_to_try, [ai_prompt, image], status_box, max_retries=3
            )

            raw_text = response.text or ""

            def extract_block(text, start_tag, end_tag):
                m = re.search(rf"{re.escape(start_tag)}(.*?){re.escape(end_tag)}", text, re.DOTALL)
                if not m:
                    return "", text
                val = m.group(1).strip().strip("`").strip()
                if val.startswith('"') and val.endswith('"') and len(val) > 2:
                    val = val[1:-1].strip()
                cleaned_text = (text[:m.start()] + text[m.end():]).strip()
                return val, cleaned_text

            p1, rem = extract_block(raw_text, "<<<PROMPT_EXT_1>>>", "<<<END_EXT_1>>>")
            p2, rem = extract_block(rem, "<<<PROMPT_EXT_2>>>", "<<<END_EXT_2>>>")
            p3, rem = extract_block(rem, "<<<PROMPT_INTERIOR>>>", "<<<END_INTERIOR>>>")

            st.session_state.ai_design_text = rem.strip()
            st.session_state.prompt_ext_1 = p1
            st.session_state.prompt_ext_2 = p2
            st.session_state.prompt_interior = p3

            st.success(f"✅ Design Plan aur 3 Alag 3D Prompts Taiyaar Hain! (Model: {used_model})")

        except Exception as e:
            err_msg = str(e)
            if "503" in err_msg or "UNAVAILABLE" in err_msg.upper():
                st.error(
                    "⚠️ Google ka server abhi bahut busy hai (503). 1–2 minute baad dobara "
                    "button dabayein—ya Sidebar mein 'Backup Model' mein koi aur available "
                    "Flash model naam daal kar try karein."
                )
            else:
                st.error(f"Error aa gaya: {err_msg}")

# --- Saved Output Display ---
if st.session_state.ai_design_text:
    st.markdown(st.session_state.ai_design_text)

if st.session_state.prompt_ext_1 or st.session_state.prompt_ext_2 or st.session_state.prompt_interior:
    st.info(
        "Free 3D Photo Kaise Banayein: Har box ke upar right corner se Copy karein -> "
        "Gemini kholein -> apni **original diwar ki photo** ke saath ek-ek karke paste karein."
    )

if st.session_state.prompt_ext_1:
    st.subheader("1️⃣ Bahar ka Look — Design 1 (Closed View)")
    st.code(textwrap.fill(st.session_state.prompt_ext_1, width=72), language=None)

if st.session_state.prompt_ext_2:
    st.subheader("2️⃣ Bahar ka Look — Design 2 (Alag Color / Pattern)")
    st.code(textwrap.fill(st.session_state.prompt_ext_2, width=72), language=None)

if st.session_state.prompt_interior:
    st.subheader("3️⃣ Andar ka Structure (Open View: Shelves, Drawers & Layout)")
    st.code(textwrap.fill(st.session_state.prompt_interior, width=72), language=None)
