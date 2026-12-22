import math
import re
import textwrap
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
if "ai_design_text" not in st.session_state:
    st.session_state.ai_design_text = ""
if "ai_3d_prompt" not in st.session_state:
    st.session_state.ai_3d_prompt = ""

# --- 2. Sheet Estimator Formula (8x4 ft standard sheet = 32 sq ft) ---
def calculate_sheets(width_ft, height_ft, depth_in, furniture_type):
    depth_ft = depth_in / 12.0
    front_area = width_ft * height_ft

    if furniture_type == "TV Unit / Wall Panel":
        ply_19mm = math.ceil((front_area * 1.4) / 32)
        back_ply = math.ceil((front_area * 0.5) / 32)
        outer_mica = math.ceil((front_area * 1.3) / 32)
        inner_mica = math.ceil((front_area * 0.6) / 32)
    else:
        verticals = max(2, math.ceil(width_ft / 3.0) + 1)
        horizontals = max(4, int(height_ft / 1.4))

        vert_area = verticals * height_ft * depth_ft
        horiz_area = horizontals * width_ft * depth_ft
        shutter_area = front_area * (1.10 if "Sliding" in furniture_type else 1.0)

        ply_19mm = math.ceil(((vert_area + horiz_area + shutter_area) * 1.15) / 32)
        back_ply = math.ceil(front_area / 32)
        outer_mica = math.ceil(((front_area + (2 * height_ft * depth_ft)) * 1.12) / 32)
        inner_mica = math.ceil((((vert_area * 2) + (horiz_area * 2) + front_area) * 1.10) / 32)

    return ply_19mm, back_ply, outer_mica, inner_mica

# --- 3. PDF Quotation Generator ---
def safe_text(text):
    cleaned = str(text).replace("₹", "Rs.").replace("–", "-").replace("—", "-")
    return cleaned.encode("latin-1", "replace").decode("latin-1")

def create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_type, style_theme,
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
        ("Work / Item", furniture_type),
        ("Design Style", style_theme),
        ("Dimensions", f"{width_ft} ft (W) x {height_ft} ft (H) | Depth: {depth_in} inch"),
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

    # Grand Total Row
    pdf.set_fill_color(230, 240, 230)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(120, 12, "  TOTAL ESTIMATE", border=1, fill=True)
    pdf.cell(70, 12, f"Rs. {total_amount:,}  ", border=1, ln=True, align="R", fill=True)

    pdf.ln(10)

    # Terms & Note
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.multi_cell(
        0, 6,
        "Note: Yeh ek andazan estimate hai. Final site measurement, laminate selection, ya design mein badlav hone par final bill thoda upar-niche ho sakta hai."
    )

    return bytes(pdf.output())

# --- 4. Sidebar Settings (API Key & Business Info) ---
with st.sidebar:
    st.header("⚙️ Settings")
    api_key = get_secret("GEMINI_API_KEY", "")
    if not api_key:
        api_key = st.text_input("Gemini API Key daalein:", type="password")
        st.caption("Free API key aistudio.google.com se milti hai.")
    else:
        st.success("✅ API Key Connected")

    st.divider()
    st.subheader("🪧 PDF Header Details")
    shop_name = st.text_input("Aapka / Shop ka Naam", value="Custom Furniture & Woodwork")
    shop_phone = st.text_input("Mobile Number (PDF ke liye)", placeholder="Jaise: 98XXXXXXXX")

    st.divider()
    if st.button("🔒 App Lock Karein"):
        st.session_state.authenticated = False
        st.session_state.ai_design_text = ""
        st.session_state.ai_3d_prompt = ""
        st.rerun()

# --- 5. Main App UI ---
st.title("🚪 AI Wall Designer & Quotation")
st.caption("Diwar ki photo daalein -> Design Ideas, Sheet Estimate, PDF Quotation aur 3D Prompt paayein")

uploaded_file = st.file_uploader(
    "📸 Diwar / Kamre ki Photo Upload karein (Camera ya Gallery se)",
    type=["jpg", "jpeg", "png"]
)

if uploaded_file:
    image = Image.open(uploaded_file)
    st.image(image, caption="Uploaded Diwar", use_container_width=True)

st.subheader("📏 1. Size aur Requirement Daalein")

col1, col2, col3 = st.columns(3)
with col1:
    width_ft = st.number_input("Chaudai (Feet)", min_value=2.0, max_value=30.0, value=8.0, step=0.5)
with col2:
    height_ft = st.number_input("Unchai (Feet)", min_value=2.0, max_value=15.0, value=7.0, step=0.5)
with col3:
    depth_in = st.number_input("Gehrai (Inch)", min_value=10, max_value=30, value=22, step=1)

total_sqft = round(width_ft * height_ft, 2)
st.info(f"📐 Total Front Area: **{total_sqft} Sq. Ft.** ({width_ft} ft x {height_ft} ft)")

furniture_type = st.selectbox(
    "Kya banana hai?",
    [
        "Sliding Wardrobe (Almirah)",
        "Normal Hinged Almirah (Darwaze wali)",
        "L-Shape Corner Wardrobe",
        "TV Unit / Wall Panel",
        "Wardrobe + Dressing Table",
        "Study Table + Bookshelf"
    ]
)

style_theme = st.selectbox(
    "Design Style / Look",
    [
        "Modern Matte (White + Wooden Teak)",
        "Luxury Glossy Acrylic / Laminate",
        "Fluted Panel + Warm LED Lights",
        "Simple & Budget-Friendly Classic",
        "Dark Grey + Walnut Wood"
    ]
)

extra_notes = st.text_area(
    "Koi khaas zaroorat? (Optional)",
    placeholder="Jaise: 3 drawer chahiye, upar loft banana hai, side mein open shelf ya switchboard bachana hai..."
)

# --- 6. Material Estimate Section ---
st.divider()
st.subheader("🪵 2. Andazan Material Estimate (8x4 ft Sheets)")
ply19, back_ply, out_mica, in_mica = calculate_sheets(width_ft, height_ft, depth_in, furniture_type)

m1, m2, m3, m4 = st.columns(4)
m1.metric("19mm Board/Ply", f"{ply19} Sheets")
m2.metric("Back Ply", f"{back_ply} Sheets")
m3.metric("Outer Mica", f"{out_mica} Sheets")
m4.metric("Inner Mica", f"{in_mica} Sheets")
st.caption("*Note: Yeh standard layout ka andaza hai; extra drawers ya heavy loft hone par 1-2 sheet badh sakti hai.*")

# --- 7. Rate & Quotation Calculator ---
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
    extra_hardware = st.number_input("Extra Hardware / Mirror / LED (₹)", min_value=0, max_value=200000, value=0, step=500)

base_amount = int(total_sqft * rate_per_sqft)
total_amount = base_amount + extra_hardware

st.success(f"💵 **Total Estimate: ₹{total_amount:,}**  (Area: {total_sqft} sq.ft × ₹{rate_per_sqft} + Extra ₹{extra_hardware:,})")

# PDF Download Button
pdf_bytes = create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_type, style_theme,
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

# WhatsApp Ready Quotation
greeting = f"Namaste {customer_name.strip()}," if customer_name.strip() else "Namaste,"
whatsapp_text = f"""{greeting}
Aapke kaam ka estimate niche diya gaya hai:

• Kaam: {furniture_type}
• Size: {width_ft} ft x {height_ft} ft ({total_sqft} Sq. Ft.) | Gehrai: {depth_in} inch
• Type: {work_mode}
• Rate: ₹{rate_per_sqft} / Sq. Ft.
• Basic Amount: ₹{base_amount:,}
• Extra (Hardware/LED/Mirror): ₹{extra_hardware:,}
-----------------------------
*Total Estimate: ₹{total_amount:,}*

(Note: Final measurement aur design changes ke hisaab se rate thoda upar-niche ho sakta hai.)"""

with st.expander("📋 WhatsApp par bhejne ke liye Text Copy karein"):
    st.code(whatsapp_text, language=None)

# --- 8. AI Design Generator Button ---
st.divider()
st.subheader("✨ 4. AI Design Ideas aur 3D Prompt (Free Tareeka)")

if st.button("✨ AI Design Ideas aur 3D Prompt Banayein", type="primary", use_container_width=True):
    if not uploaded_file:
        st.warning("⚠️ Pehle upar diwar ki photo upload karein.")
    elif not api_key:
        st.warning("⚠️ Left side menu (Sidebar) mein apni Free Gemini API Key daalein.")
    else:
        with st.spinner("Diwar ko scan karke best design bana rahe hain..."):
            try:
                client = genai.Client(api_key=api_key)

                prompt = f"""
                Tum ek expert Indian Furniture & Interior Designer aur Master Carpenter ho.
                Is uploaded diwar ki photo ko dhyan se dekho (khidki, darwaza, switchboard, corner, ceiling, staircase slope, clutter aur floor color ko notice karo).

                Customer ki Details:
                - Size: {width_ft} ft chaudai x {height_ft} ft unchai x {depth_in} inch gehrai
                - Banana hai: {furniture_type}
                - Style/Color: {style_theme}
                - Khaas zaroorat: {extra_notes if extra_notes else 'Koi extra note nahi'}

                In 3 sections mein saaf aur practical jawaab do (aasaan Hinglish mein):

                ### 1. Is Diwar ke Liye Best Design Idea
                Photo ke hisaab se batayein ki yahan kaunsa design sabse badhiya lagega, aur switchboard/corner/window/staircase ko kaise adjust karein.

                ### 2. Andar ka Layout (Space Planning)
                Drawers, hanging rod, shelves, aur loft ka best batwara (inch/feet ke hisaab se).

                ### 3. Color, Mica & Hardware Tips
                Diwar aur floor ke hisaab se best 2 laminate (mica) combinations aur sahi hardware/channel/track tips.

                Aakhir mein, sirf ek detailed photorealistic English prompt niche diye gaye markers ke beech mein likho (quotes ya extra heading mat daalna):
                <<<PROMPT_START>>>
                (Yahan sirf English prompt likho jise original room photo ke saath Gemini mein daal kar realistic 3D photo ban sake. Prompt mein zaroor likhna ki original room layout, floor, lighting aur surrounding walls same rahein, maujooda saaman/clutter ki jagah yeh naya {furniture_type} fit ho, exact dimensions {width_ft} ft width x {height_ft} ft height x {depth_in} inches depth aur style {style_theme} ho.)
                <<<PROMPT_END>>>
                """

                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=[prompt, image]
                )

                raw_text = response.text or ""
                match = re.search(r"<<<PROMPT_START>>>(.*?)<<<PROMPT_END>>>", raw_text, re.DOTALL)

                if match:
                    clean_prompt = match.group(1).strip().strip("`").strip()
                    if clean_prompt.startswith('"') and clean_prompt.endswith('"') and len(clean_prompt) > 2:
                        clean_prompt = clean_prompt[1:-1].strip()
                    display_text = (raw_text[:match.start()] + raw_text[match.end():]).strip()
                    display_text = re.sub(
                        r"\n?(?:#{1,4}\s*|\*{2}\s*)4\.[^\n]*$",
                        "",
                        display_text,
                        flags=re.IGNORECASE
                    ).strip()
                    st.session_state.ai_design_text = display_text
                    st.session_state.ai_3d_prompt = clean_prompt
                else:
                    st.session_state.ai_design_text = raw_text
                    st.session_state.ai_3d_prompt = ""

                st.success("✅ Design Plan aur 3D Prompt Taiyaar Hai!")

            except Exception as e:
                st.error(f"Error aa gaya: {e}")

# --- Saved AI Output Display ---
if st.session_state.ai_design_text:
    st.markdown(st.session_state.ai_design_text)

if st.session_state.ai_3d_prompt:
    st.subheader("📋 3D Photo Prompt (1-Click Copy)")
    st.caption("Box ke upar right corner mein Copy icon par click karein:")
    wrapped_prompt = textwrap.fill(st.session_state.ai_3d_prompt, width=70)
    st.code(wrapped_prompt, language=None)
    st.info(
        "Free 3D Photo Steps: "
        "1) Upar wala prompt Copy karein  ->  "
        "2) Gemini app/website kholein  ->  "
        "3) Diwar ki original photo upload karke prompt paste kar dein."
    )
