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
PROMPT_KEYS = [
    "ai_design_text",
    "prompt_ext_1",
    "prompt_ext_2",
    "prompt_interior",
    "prompt_blueprint"
]
for key in PROMPT_KEYS:
    if key not in st.session_state:
        st.session_state[key] = ""

# --- Helpers ---
def fmt_dim(inches):
    inches = round(max(0.0, inches), 1)
    ft = int(inches // 12)
    rem = round(inches - (ft * 12), 1)
    rem_str = f"{int(rem)}" if rem == int(rem) else f"{rem}"
    in_str = f"{int(inches)}" if inches == int(inches) else f"{inches}"
    if ft == 0:
        return f'{in_str}"'
    if rem == 0:
        return f'{ft} ft ({in_str}")'
    return f'{ft} ft {rem_str}" ({in_str}")'

def get_slope_description(wall_shape, h_left_ft, h_right_ft, width_ft):
    if "Left Oonchi" in wall_shape and h_left_ft > h_right_ft:
        return (
            f"SLOPED / STAIRCASE WALL: Left edge height is {h_left_ft:.1f} ft "
            f"({h_left_ft*12:.0f} in) and slopes diagonally DOWN toward the right edge "
            f"at {h_right_ft:.1f} ft ({h_right_ft*12:.0f} in) over {width_ft:.1f} ft width. "
            f"The top edge of the furniture MUST follow this diagonal slope seamlessly—"
            f"DO NOT build a flat rectangular box and DO NOT straighten the sloped wall."
        )
    if "Left Neechi" in wall_shape and h_right_ft > h_left_ft:
        return (
            f"SLOPED / STAIRCASE WALL: Left edge height is {h_left_ft:.1f} ft "
            f"({h_left_ft*12:.0f} in) and slopes diagonally UP toward the right edge "
            f"at {h_right_ft:.1f} ft ({h_right_ft*12:.0f} in) over {width_ft:.1f} ft width. "
            f"The top edge of the furniture MUST follow this diagonal slope seamlessly—"
            f"DO NOT build a flat rectangular box and DO NOT straighten the sloped wall."
        )
    if "Khacha" in wall_shape:
        return (
            f"RECESSED WALL NICHE (aala): Fit the furniture flush inside the existing "
            f"cavity/niche ({width_ft:.1f} ft wide x {h_left_ft:.1f} ft high) without "
            f"changing the surrounding wall plaster edges."
        )
    if "L-Shape" in wall_shape:
        return (
            f"L-SHAPE CORNER WALL: Follow both intersecting corner walls cleanly at "
            f"{h_left_ft:.1f} ft height without blocking doorways or windows."
        )
    if "Khidki" in wall_shape:
        return (
            f"WALL WITH OBSTACLES: Keep any visible window, door, beam, or switchboard "
            f"fully accessible and build neatly around it within {width_ft:.1f} ft x {h_left_ft:.1f} ft."
        )
    return (
        f"STRAIGHT RECTANGULAR WALL: Keep overall width {width_ft:.1f} ft and height "
        f"{h_left_ft:.1f} ft matching the exact existing wall boundary."
    )

# --- 2. Accurate Carpenter Size & Layout Blueprint ---
def calculate_size_plan(
    width_ft, h_left_ft, h_right_ft, depth_in,
    furniture_type, wall_shape, num_shelves, num_drawers, num_doors_override=0
):
    W_in = width_ft * 12.0
    H_L = h_left_ft * 12.0
    H_R = h_right_ft * 12.0
    H_max = max(H_L, H_R)
    H_min = min(H_L, H_R)
    is_sloped = ("Tirchi" in wall_shape) and (abs(H_L - H_R) >= 1.0)

    def h_at(x_in):
        if W_in <= 0:
            return H_L
        ratio = max(0.0, min(1.0, x_in / W_in))
        return H_L + ratio * (H_R - H_L)

    door_lines = []
    drawer_lines = []
    shelf_lines = []
    zone_lines = []

    is_sliding = "Sliding" in furniture_type
    if num_doors_override > 0:
        n_doors = num_doors_override
    elif is_sliding:
        n_doors = 2 if W_in <= 72 else (3 if W_in <= 108 else 4)
    elif furniture_type in ["Double Bed (Box / Drawer wala)", "Sofa (Wooden Frame / Diwan)"]:
        n_doors = 0
    elif furniture_type == "TV Unit / Wall Panel":
        n_doors = max(2, min(4, math.ceil(W_in / 20.0)))
    elif furniture_type == "Mandir / Pooja Unit":
        n_doors = 2
    else:
        n_doors = max(2, math.ceil(W_in / 18.0))

    # --- Door / Bay Breakdown ---
    if n_doors > 0:
        bay_w = W_in / n_doors
        if is_sliding and not is_sloped:
            overlap = 1.5
            shutter_w = bay_w + (overlap * (n_doors - 1) / n_doors)
            door_lines.append(
                f"{n_doors} Sliding Shutters (har ek): Chaudai {shutter_w:.1f}\" × Unchai {fmt_dim(H_L - 2.0)} (approx {overlap}\" overlap)"
            )
        elif is_sloped:
            for i in range(n_doors):
                x1 = i * bay_w
                x2 = (i + 1) * bay_w
                ha = h_at(x1)
                hb = h_at(x2)
                door_lines.append(
                    f"Bay / Darwaza {i+1} (Left se {x1:.0f}\"-{x2:.0f}\"): "
                    f"Chaudai {bay_w:.1f}\" | Unchai: {ha:.1f}\" (left) se {hb:.1f}\" (right) "
                    f"[min {min(ha, hb):.1f}\" / max {max(ha, hb):.1f}\"]"
                )
        else:
            door_lines.append(
                f"{n_doors} Darwaze (har ek): Chaudai {bay_w:.1f}\" × Unchai {fmt_dim(H_L - (3.0 if 'Box' in furniture_type else 0.0))}"
            )
    else:
        door_lines.append("Is item mein front hinged/sliding darwaze nahi hain.")

    # --- Furniture-Specific Zones, Drawers & Shelves ---
    if furniture_type == "Study Table + Bookshelf":
        plinth = 3.0
        desk_h = 30.0
        back_open_end = 48.0
        ped_w = min(20.0, max(14.0, round(W_in * 0.30, 1)))
        knee_w = max(20.0, W_in - ped_w)
        zone_lines.append(f"Plinth / Skirting: Floor se 0\"–{plinth:.0f}\"")
        zone_lines.append(f"Study Table Top Height: Floor se {fmt_dim(desk_h)} (Gehrai {depth_in}\")")
        zone_lines.append(f"Knee / Chair Space: Chaudai {fmt_dim(knee_w)} | Side Pedestal: {ped_w:.1f}\"")
        zone_lines.append(f"Table ke Upar Khula Gap: {desk_h:.0f}\"–{back_open_end:.0f}\" (18\" laptop/monitor ke liye)")

        if num_drawers > 0:
            d_depth = max(10.0, depth_in - 2.5)
            d_box_w = max(10.0, ped_w - 1.0)
            avail_h = desk_h - plinth - 1.0
            d_h = min(8.0, max(5.0, round(avail_h / max(num_drawers, 1), 1)))
            if num_drawers == 1:
                drawer_lines.append(
                    f"Droj 1 (Desk ke niche / side): Front {min(22.0, knee_w - 2):.1f}\" × {d_h:.1f}\" "
                    f"(Box: {min(21.0, knee_w - 3):.1f}\" × {d_depth:.1f}\" deep) — Floor se {desk_h - d_h - 1:.1f}\"–{desk_h - 1:.1f}\""
                )
            else:
                curr = desk_h - 1.0
                for d_i in range(num_drawers):
                    top_y = curr
                    bot_y = max(plinth, curr - d_h)
                    drawer_lines.append(
                        f"Droj {d_i+1} (Side Pedestal): Front {ped_w:.1f}\" × {top_y - bot_y:.1f}\" "
                        f"(Box: {d_box_w:.1f}\" × {d_depth:.1f}\" deep, 1\" channel clearance) — "
                        f"Floor se {bot_y:.1f}\"–{top_y:.1f}\""
                    )
                    curr = bot_y - 0.5
        else:
            drawer_lines.append("Koi drawer nahi (0 droj)")

        if num_shelves > 0:
            usable_span = H_max - back_open_end
            if usable_span > 10:
                gap = usable_span / (num_shelves + 1)
                for s_i in range(num_shelves):
                    sh_y = back_open_end + gap * (s_i + 1)
                    slope_note = ""
                    if is_sloped:
                        slope_note = " (sirf un bays mein jahan ceiling isse upar ho)"
                    shelf_lines.append(
                        f"Bookshelf {s_i+1}: Floor se {fmt_dim(sh_y)} par "
                        f"(Gap ~{gap:.1f}\", Gehrai ~10\"–12\"){slope_note}"
                    )
            else:
                shelf_lines.append("Upper height kam hai; bookshelf ki jagah open rack rakhein.")
        else:
            shelf_lines.append("Koi alag ply shelf nahi (0 shelves)")

    elif "Kitchen" in furniture_type:
        plinth = 4.0
        counter_h = 33.0
        zone_lines.append(f"Skirting / Legs: Floor se 0\"–{plinth:.0f}\"")
        zone_lines.append(f"Granite Counter Top Height: Floor se {fmt_dim(counter_h)} (Gehrai {depth_in}\")")
        if "Full Box" in furniture_type and H_max > 40:
            zone_lines.append(f"Backsplash Khula Gap: {counter_h:.0f}\"–56\" (approx 23\")")
            zone_lines.append(f"Wall Cabinet Zone: Floor se 56\" se {fmt_dim(H_max)} tak (Gehrai 12\")")

        if num_drawers > 0:
            b_w = min(24.0, max(15.0, round(W_in / max(3, num_drawers), 1)))
            std_heights = [5.0, 7.0, 9.0, 7.0]
            curr = counter_h - 2.0
            for d_i in range(num_drawers):
                dh = std_heights[d_i % len(std_heights)]
                if curr - dh < plinth:
                    dh = max(4.5, curr - plinth)
                drawer_lines.append(
                    f"Basket / Droj {d_i+1}: Front {b_w:.1f}\" × {dh:.1f}\" "
                    f"(Depth {depth_in - 2.0:.0f}\") — Floor se {max(plinth, curr - dh):.1f}\"–{curr:.1f}\""
                )
                curr -= dh
                if curr <= plinth + 4:
                    curr = counter_h - 2.0
        else:
            drawer_lines.append("Koi drawer/basket nahi (0 droj)")

        if num_shelves > 0:
            if "Full Box" in furniture_type and H_max > 60:
                gap = (H_max - 56.0) / (num_shelves + 1)
                for s_i in range(num_shelves):
                    shelf_lines.append(f"Wall Cabinet Shelf {s_i+1}: Floor se {fmt_dim(56.0 + gap * (s_i + 1))} (Gap ~{gap:.1f}\")")
            else:
                gap = (counter_h - 2.0 - plinth) / (num_shelves + 1)
                for s_i in range(num_shelves):
                    shelf_lines.append(f"Base Cabinet Shelf {s_i+1}: Floor se {fmt_dim(plinth + gap * (s_i + 1))} (Gap ~{gap:.1f}\")")
        else:
            shelf_lines.append("Koi alag ply shelf nahi (0 shelves)")

    elif furniture_type == "Double Bed (Box / Drawer wala)":
        box_h = depth_in
        zone_lines.append(f"Bed Size: {width_ft:.1f} ft (Chaudai) × {h_left_ft:.1f} ft (Lambaai)")
        zone_lines.append(f"Box / Storage Height: {box_h}\" (mattress iske upar 4\"–6\")")
        zone_lines.append(f"Headboard Height: Floor se approx 36\"–42\"")
        if num_drawers > 0:
            dw = min(30.0, max(20.0, round((h_left_ft * 12.0 - 14.0) / max(1, math.ceil(num_drawers / 2)), 1)))
            dh = max(7.0, box_h - 4.0)
            dd = min(24.0, max(16.0, round((W_in / 2.0) - 3.0, 1)))
            drawer_lines.append(
                f"{num_drawers} Bed Drawers (har ek): Front {dw:.1f}\" × {dh:.1f}\" | "
                f"Depth ~{dd:.0f}\" (Box width {dw - 1.0:.1f}\", 1\" channel clearance)"
            )
        else:
            drawer_lines.append("Top-lift box storage (0 drawers)")
        shelf_lines.append("Bed ke andar fixed compartment partitions (2–4 boxes).")

    elif furniture_type == "TV Unit / Wall Panel":
        c_bot = 6.0
        c_top = 18.0
        zone_lines.append(f"Lower Floating Console: Floor se {c_bot:.0f}\"–{c_top:.0f}\" (Gehrai {min(16, depth_in)}\")")
        zone_lines.append(f"Setup-Box / Open Niche: ~18\"–24\" | TV Center Height: Floor se ~44\"–48\"")
        if num_drawers > 0:
            dw = W_in / num_drawers
            drawer_lines.append(
                f"{num_drawers} Console Drawers: har ek {dw:.1f}\" wide × {c_top - c_bot - 1.5:.1f}\" high "
                f"× {max(10, min(14, depth_in - 2))}\" deep (Floor se {c_bot + 0.5:.1f}\"–{c_top - 1.0:.1f}\")"
            )
        else:
            drawer_lines.append("Koi console drawer nahi")
        for s_i in range(num_shelves):
            shelf_lines.append(f"Display / Open Shelf {s_i+1}: Floor se {fmt_dim(22.0 + (s_i + 1) * 14.0)} (Gehrai ~8\"–10\")")
        if num_shelves == 0:
            shelf_lines.append("Koi side open shelf nahi")

    elif furniture_type == "Mandir / Pooja Unit":
        base_h = 28.0
        zone_lines.append(f"Lower Base Cabinet: Floor se 0\"–{base_h:.0f}\" (Gehrai {min(16, depth_in)}\")")
        zone_lines.append(f"Pooja Platform: Floor se {base_h:.0f}\" | Murti Zone: {base_h:.0f}\"–{min(H_max - 8, base_h + 28):.0f}\"")
        if num_drawers > 0:
            dw = min(W_in - 2.0, W_in / max(1, num_drawers))
            drawer_lines.append(
                f"{num_drawers} Pooja / Thali Drawers: Front {dw:.1f}\" × 6.0\" "
                f"(Box {dw - 1.0:.1f}\" × {max(10, depth_in - 2)}\" deep) — Floor se 22\"–28\""
            )
        else:
            drawer_lines.append("Koi pooja drawer nahi")
        if num_shelves > 0:
            gap = max(8.0, (base_h - 8.0) / (num_shelves + 1))
            for s_i in range(num_shelves):
                shelf_lines.append(f"Lower Storage Shelf {s_i+1}: Floor se {fmt_dim(3.0 + gap * (s_i + 1))}")
        else:
            shelf_lines.append("Koi extra shelf nahi")

    else:
        # Wardrobes / Frame Almirah (Bina Box) / Custom / Sofa
        is_bina_box = "Bina Box" in furniture_type
        plinth = 0.0 if is_bina_box else 3.0
        has_loft = (not is_bina_box) and (H_min >= 84.0)
        main_top = (H_min - 18.0) if (has_loft and not is_sloped) else H_max

        if not is_bina_box:
            zone_lines.append(f"Plinth / Skirting: Floor se 0\"–{plinth:.0f}\"")
        else:
            zone_lines.append("Bina Box: Cemented niche/diwar ki maujooda height par frame lagega.")

        if has_loft and not is_sloped:
            zone_lines.append(f"Upper Loft Zone: Floor se {fmt_dim(main_top)} se {fmt_dim(H_L)} (18\" height)")

        # Drawers inside bottom section
        drawer_top = plinth
        if num_drawers > 0:
            bay_count = max(1, n_doors)
            d_bay_w = max(14.0, round(W_in / max(2, math.ceil(W_in / 30.0)), 1))
            d_h = 7.0
            d_depth = max(10.0, depth_in - 2.0)
            curr = plinth + (4.0 if not is_bina_box else 1.0)
            for d_i in range(num_drawers):
                drawer_lines.append(
                    f"Droj {d_i+1}: Front {d_bay_w:.1f}\" × {d_h:.1f}\" "
                    f"(Box: {d_bay_w - 1.0:.1f}\" × {d_depth:.0f}\" deep, 1\" channel clearance) — "
                    f"Floor se {curr:.1f}\"–{curr + d_h:.1f}\""
                )
                curr += d_h + 0.5
            drawer_top = curr
        else:
            drawer_lines.append("Koi drawer nahi (0 droj)")

        if "Wardrobe" in furniture_type or "Almirah" in furniture_type:
            rod_y = min(main_top - 4.0, max(drawer_top + 38.0, 62.0))
            zone_lines.append(f"Hanging Rod Height (kapde latkane ke liye): Floor se approx {fmt_dim(rod_y)}")

        if num_shelves > 0:
            avail_top = (H_min - 18.0) if (has_loft and not is_sloped) else H_max
            start_y = max(drawer_top + 2.0, plinth + 10.0)
            if avail_top - start_y > 10.0:
                gap = (avail_top - start_y) / (num_shelves + 1)
                for s_i in range(num_shelves):
                    sh_y = start_y + gap * (s_i + 1)
                    s_note = " (sloped ceiling ke niche tak hi)" if is_sloped else ""
                    shelf_lines.append(
                        f"Shelf {s_i+1}: Floor se {fmt_dim(sh_y)} par (Gap ~{gap:.1f}\"){s_note}"
                    )
            else:
                shelf_lines.append("Height kam hone ke karan 1 beech ki shelf hi recommended hai.")
        else:
            if is_bina_box:
                shelf_lines.append("Maujooda cemented shelves use hongi (alag ply shelf: 0).")
            else:
                shelf_lines.append("Koi extra ply shelf nahi (0 shelves).")

    flat_summary = []
    flat_summary.extend([f"Door: {l}" for l in door_lines])
    flat_summary.extend([f"Drawer: {l}" for l in drawer_lines])
    flat_summary.extend([f"Shelf: {l}" for l in shelf_lines])
    flat_summary.extend([f"Zone: {l}" for l in zone_lines])

    prompt_size_block = "; ".join(flat_summary)
    return {
        "door_lines": door_lines,
        "drawer_lines": drawer_lines,
        "shelf_lines": shelf_lines,
        "zone_lines": zone_lines,
        "flat_summary": flat_summary,
        "prompt_size_block": prompt_size_block,
    }

# --- 3. Accurate Sheet Estimator (8x4 ft standard sheet = 32 sq ft) ---
def calculate_sheets(
    width_ft, h_left_ft, h_right_ft, depth_in, furniture_type,
    num_shelves=2, num_drawers=2, open_sides=0
):
    W = width_ft
    is_plan_based = furniture_type in ["Double Bed (Box / Drawer wala)", "Sofa (Wooden Frame / Diwan)"]
    H = h_left_ft if is_plan_based else (h_left_ft + h_right_ft) / 2.0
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
        frame_width_ft = 0.45 if is_sliding else 0.42
        frame_sq = 2 * (W + H) * frame_width_ft
        drawer_19_sq = num_drawers * 3.5
        drawer_12_sq = num_drawers * 3.0

        ply_19 = ((shutter_sq + frame_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (drawer_12_sq * 1.08) / 32.0 if num_drawers > 0 else 0.0
        visible_frame_front = 2 * (W + H) * 0.17
        outer_mica = ((shutter_sq + visible_frame_front + (num_drawers * 1.5)) * 1.10) / 32.0
        inner_mica = ((shutter_sq + (num_drawers * 4.5)) * 1.10) / 32.0

        back_label = "Drawer Ply (12mm)" if num_drawers > 0 else "Back Ply (Diwar hai)"
        note = "Bina Box (Frame Almirah) mein pakki diwar aur cement shelves maani gayi hain, isliye board aur mica kam lagta hai."
        breakdown = [
            f"Shutters: {shutter_sq:.1f} sq.ft | Frame Patti: {frame_sq:.1f} sq.ft",
            f"Drawers (19mm/12mm): {drawer_19_sq:.1f} / {drawer_12_sq:.1f} sq.ft"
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

        inner_sq = (
            (2 * H * D) + (inner_verts * 2 * H * D) + (2 * W * D)
            + (num_shelves * 2 * W * D) + corner_extra
            + front_area + shutter_sq + (num_drawers * 4.5)
        )
        inner_mica = (inner_sq * wastage_mica) / 32.0
        note = f"Body 19mm: ~{body_ply:.1f} sheets | Shutters 19mm: ~{shutter_ply:.1f} sheets (Average height {H:.2f} ft)."
        breakdown = [
            f"Verticals ({total_verts}): {vert_sq:.1f} sq.ft | Shelves+Top/Bot: {horiz_sq:.1f} sq.ft",
            f"Shutters: {shutter_sq:.1f} sq.ft | Drawers ({num_drawers}): {drawer_19_sq:.1f} sq.ft",
            f"Inner Mica area (wastage se pehle): {inner_sq:.1f} sq.ft"
        ]

    elif furniture_type == "Double Bed (Box / Drawer wala)":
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
        breakdown = [f"Platform: {top_platform:.1f} sq.ft | Sides+Ribs: {outer_sides + internal_ribs:.1f} sq.ft"]

    elif furniture_type == "Kitchen (Modular / Full Box)":
        base_h = min(H, 2.75)
        wall_h = max(0.0, H - base_h)
        wall_d = 1.0
        verts = max(2, math.ceil(W / 2.5) + 1)
        base_vert = verts * base_h * D
        base_horiz = (1.8 + (num_shelves * 0.4)) * W * D
        wall_vert = verts * wall_h * wall_d if wall_h > 0 else 0.0
        wall_horiz = (2.0 + (num_shelves * 0.5)) * W * wall_d if wall_h > 0 else 0.0
        shutter_sq = W * (base_h + wall_h)
        drawer_19_sq = num_drawers * 4.0

        ply_19 = ((base_vert + base_horiz + wall_vert + wall_horiz + shutter_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (W * (base_h + wall_h) * 1.06) / 32.0
        outer_mica = ((shutter_sq + (open_sides * (base_h * D + wall_h * wall_d))) * 1.12) / 32.0
        inner_sq = shutter_sq + (W * (base_h + wall_h)) + ((base_vert + wall_vert) * 1.6) + ((base_horiz + wall_horiz) * 1.7) + (num_drawers * 5.0)
        inner_mica = (inner_sq * wastage_mica) / 32.0
        ply_label = "19mm BWP/Marine Ply"
        note = "BWP 710 Marine Ply recommend hoti hai."
        breakdown = [f"Base + Wall Box: {base_vert + base_horiz + wall_vert + wall_horiz:.1f} sq.ft | Shutters: {shutter_sq:.1f} sq.ft"]

    elif furniture_type == "Kitchen Box / Base Cabinets (Sirf Box / Granite ke Niche)":
        verts = max(2, math.ceil(W / 2.5) + 1)
        vert_sq = verts * H * D
        horiz_sq = (1.1 + (num_shelves * 0.6)) * W * D
        shutter_sq = W * H
        drawer_19_sq = num_drawers * 4.0
        ply_19 = ((vert_sq + horiz_sq + shutter_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (W * H * 1.05) / 32.0
        outer_mica = ((shutter_sq + (open_sides * H * D)) * 1.12) / 32.0
        inner_sq = shutter_sq + (W * H) + (vert_sq * 1.6) + (horiz_sq * 1.7) + (num_drawers * 5.0)
        inner_mica = (inner_sq * wastage_mica) / 32.0
        ply_label = "19mm BWP/Marine Ply"
        breakdown = [f"Base Box: {vert_sq + horiz_sq:.1f} sq.ft | Shutters: {shutter_sq:.1f} sq.ft"]

    elif furniture_type == "Sofa (Wooden Frame / Diwan)":
        seat_sq = W * H
        back_frame_sq = W * 2.2
        arms_sq = 2 * H * 1.8
        base_walls_sq = 2 * (W + H) * D
        ply_19 = ((seat_sq + back_frame_sq + arms_sq + base_walls_sq) * 1.10) / 32.0
        back_ply = (seat_sq * 1.05) / 32.0
        outer_mica = ((base_walls_sq + arms_sq) * 1.08) / 32.0
        inner_mica = (seat_sq * 1.05) / 32.0
        note = "Solid wood frame, foam aur kapde ka kharcha alag se jodein."
        breakdown = [f"Seat+Back+Arms: {seat_sq + back_frame_sq + arms_sq:.1f} sq.ft"]

    elif furniture_type == "Mandir / Pooja Unit":
        use_d = min(D, 1.35)
        vert_sq = 2 * H * use_d
        horiz_sq = (2 + num_shelves) * W * use_d
        shutter_sq = W * min(H * 0.4, 2.0)
        drawer_19_sq = num_drawers * 3.0
        ply_19 = ((vert_sq + horiz_sq + shutter_sq + drawer_19_sq) * 1.15) / 32.0
        back_ply = (front_area * 1.08) / 32.0
        outer_mica = (((shutter_sq + (open_sides * H * use_d) + (front_area * 0.25)) * 1.12) / 32.0)
        inner_mica = ((front_area + vert_sq + horiz_sq + (num_drawers * 3.5)) * 1.10) / 32.0
        note = "CNC jaali aur LED ka kharcha alag se jodein."
        breakdown = [f"Panels+Shelves: {vert_sq + horiz_sq:.1f} sq.ft | Back/Jaali: {front_area:.1f} sq.ft"]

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
        note = "Fluted/WPC louvers alag se jodein."
        breakdown = [f"Wall Panel: {panel_sq * 0.90:.1f} sq.ft | Console: {console_sq:.1f} sq.ft"]

    elif furniture_type == "Study Table + Bookshelf":
        table_sq = W * D
        shelf_d = 0.85
        verts = max(2, math.ceil(W / 2.5))
        upper_h = max(1.0, H - 4.0)  # desk ke upar bookshelf height
        shelf_sq = (verts * upper_h * shelf_d) + (num_shelves * W * shelf_d)
        legs_sq = 2 * 2.5 * D
        drawer_19_sq = num_drawers * 3.5
        ply_19 = ((table_sq + shelf_sq + legs_sq + drawer_19_sq) * wastage_board) / 32.0
        back_ply = (W * upper_h * 1.05) / 32.0
        outer_mica = ((table_sq + legs_sq + (open_sides * upper_h * shelf_d)) * 1.12) / 32.0
        inner_mica = ((shelf_sq * 1.6) + (num_drawers * 4.0)) / 32.0
        breakdown = [
            f"Desk Top + Legs: {table_sq + legs_sq:.1f} sq.ft",
            f"Upper Bookshelf (avg ht {upper_h:.1f} ft): {shelf_sq:.1f} sq.ft | Drawers: {drawer_19_sq:.1f} sq.ft"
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
        breakdown = [f"Box area: {vert_sq + horiz_sq:.1f} sq.ft | Front: {shutter_sq:.1f} sq.ft"]

    return {
        "ply_19": ply_19,
        "back_ply": back_ply,
        "outer_mica": outer_mica,
        "inner_mica": inner_mica,
        "ply_label": ply_label,
        "back_label": back_label,
        "note": note,
        "breakdown": breakdown,
        "avg_h_ft": H,
    }

# --- 4. Gemini Call with Auto-Retry (503 / 429 Fix) ---
def call_gemini_with_retry(client, models_to_try, contents, status_box, max_retries=3):
    last_error = None
    for model_name in models_to_try:
        for attempt in range(max_retries):
            try:
                status_box.info(f"⏳ AI photo aur size analyze kar raha hai... ({model_name}, Try {attempt + 1}/{max_retries})")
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
                    break
    status_box.empty()
    raise last_error

# --- Flexible Tag Extractor (handles <<, <<<, >, >>> mistakes) ---
def extract_block(text, start_name, end_name):
    pattern = rf"<{{1,4}}\s*{re.escape(start_name)}\s*>{{1,4}}(.*?)<{{1,4}}\s*{re.escape(end_name)}\s*>{{1,4}}"
    m = re.search(pattern, text, re.DOTALL | re.IGNORECASE)
    if not m:
        return "", text
    val = m.group(1).strip().strip("`").strip()
    if val.startswith('"') and val.endswith('"') and len(val) > 2:
        val = val[1:-1].strip()
    cleaned_text = (text[:m.start()] + text[m.end():]).strip()
    return val, cleaned_text

# --- 5. PDF Quotation Generator ---
def safe_text(text):
    cleaned = (
        str(text)
        .replace("₹", "Rs.")
        .replace("×", "x")
        .replace("–", "-")
        .replace("—", "-")
    )
    return cleaned.encode("latin-1", "replace").decode("latin-1")

def create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_name, style_theme, wall_shape,
    width_ft, h_left_ft, h_right_ft, depth_in, total_sqft, work_mode,
    rate_per_sqft, base_amount, extra_hardware, total_amount, extra_notes,
    size_lines, include_sizes
):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)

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
    today_str = datetime.now().strftime("%d-%m-%Y")
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(100, 8, "QUOTATION / ESTIMATE", ln=False)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Date: {today_str}", ln=True, align="R")
    pdf.line(10, pdf.get_y() + 2, 200, pdf.get_y() + 2)
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(38, 8, "Customer Name:", ln=False)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, safe_text(customer_name if customer_name else "Valued Customer"), ln=True)
    pdf.ln(4)

    pdf.set_fill_color(240, 244, 248)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 9, "  Work Specifications", ln=True, fill=True)
    pdf.ln(2)

    ht_text = (
        f"Left {h_left_ft} ft / Right {h_right_ft} ft"
        if abs(h_left_ft - h_right_ft) >= 0.1
        else f"{h_left_ft} ft"
    )
    details = [
        ("Work / Item", furniture_name),
        ("Wall Shape", wall_shape),
        ("Design Style", style_theme),
        ("Dimensions", f"Width: {width_ft} ft | Height: {ht_text} | Depth: {depth_in} in"),
        ("Total Area", f"{total_sqft} Sq. Ft."),
        ("Work Type", work_mode),
    ]
    for label, val in details:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(45, 7, f"  {label}:", ln=False)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 7, safe_text(val), ln=True)

    if extra_notes:
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(45, 7, "  Special Notes:", ln=False)
        pdf.set_font("Helvetica", "", 10)
        pdf.multi_cell(0, 7, safe_text(extra_notes))

    pdf.ln(5)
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
        pdf.cell(120, 10, "  Extra Hardware / Mirror / LED / Wood", border=1)
        pdf.cell(70, 10, f"Rs. {extra_hardware:,}  ", border=1, ln=True, align="R")

    pdf.set_fill_color(230, 240, 230)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(120, 12, "  TOTAL ESTIMATE", border=1, fill=True)
    pdf.cell(70, 12, f"Rs. {total_amount:,}  ", border=1, ln=True, align="R", fill=True)

    if include_sizes and size_lines:
        pdf.ln(8)
        pdf.set_fill_color(240, 244, 248)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 8, "  Tentative Door, Drawer & Shelf Sizes", ln=True, fill=True)
        pdf.ln(2)
        pdf.set_font("Helvetica", "", 9)
        for line in size_lines:
            pdf.set_x(10)
            pdf.multi_cell(0, 5.5, safe_text(f"- {line}"))

    pdf.ln(8)
    pdf.set_x(10)
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(90, 90, 90)
    pdf.multi_cell(
        0, 6,
        "Note: Yeh ek andazan estimate hai. Final site measurement, laminate selection, ya design badalne par final bill thoda upar-niche ho sakta hai."
    )
    return bytes(pdf.output())

# --- 6. Sidebar Settings ---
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
        placeholder="Agar AI Studio mein koi aur Flash model ho"
    )

    st.divider()
    st.subheader("🪧 PDF Header Details")
    shop_name = st.text_input("Aapka / Shop ka Naam", value="Custom Furniture & Woodwork")
    shop_phone = st.text_input("Mobile Number (PDF ke liye)", placeholder="Jaise: 98XXXXXXXX")

    st.divider()
    if st.button("🔒 App Lock Karein"):
        st.session_state.authenticated = False
        for k in PROMPT_KEYS:
            st.session_state[k] = ""
        st.rerun()

# --- 7. Main App UI ---
st.title("🚪 AI Wall Designer & Naap Blueprint")
st.caption("Photo + Wall Shape daalein -> Exact Darwaza/Droj/Shelf Size, Sheet Estimate, PDF Quotation aur 4 Copy Prompts")

uploaded_file = st.file_uploader(
    "📸 Diwar / Kamre ki Photo Upload karein (JPG / PNG / WEBP)",
    type=["jpg", "jpeg", "png", "webp"]
)
st.caption("*Tip: `.heic` photo sidha upload na ho toh Screenshot ya JPG save karke daalein.*")

image = None
if uploaded_file:
    try:
        image = Image.open(uploaded_file).convert("RGB")
        st.image(image, caption="Uploaded Diwar", use_container_width=True)
    except Exception as img_err:
        st.error(f"Photo khulne mein error: {img_err}")

st.subheader("📏 1. Item, Diwar ka Shape aur Size Daalein")

FURNITURE_OPTIONS = [
    "Study Table + Bookshelf",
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
    "Custom (Apna Naam Khud Likhein)"
]

furniture_type = st.selectbox("Kya banana hai?", FURNITURE_OPTIONS)
if furniture_type == "Custom (Apna Naam Khud Likhein)":
    custom_name = st.text_input("Custom Furniture ka Naam:", placeholder="Jaise: Shoe Rack, Crockery Unit...")
    furniture_name = custom_name.strip() if custom_name.strip() else "Custom Furniture"
else:
    furniture_name = furniture_type

WALL_SHAPES = [
    "Seedhi Diwar (Rectangular / Flat)",
    "Tirchi Diwar — Left Oonchi, Right Neechi (Staircase Slope)",
    "Tirchi Diwar — Left Neechi, Right Oonchi (Staircase Slope)",
    "Diwar ke Andar Khacha / Alaa (Recessed Niche)",
    "L-Shape Corner Wall",
    "Khidki / Darwaza / Beam Beech Mein Hai"
]
wall_shape = st.selectbox("🧱 Diwar ka Shape (Zaroori — taaki design tirchi na bigde)", WALL_SHAPES)

is_sloped_wall = "Tirchi Diwar" in wall_shape

if is_sloped_wall:
    st.caption("ℹ️ Tirchi diwar (seedhiyon ke niche) ke liye **Left** aur **Right** dono kinaron ki alag unchai daalein.")
    sc1, sc2, sc3, sc4 = st.columns(4)
    with sc1:
        width_ft = st.number_input("Chaudai (ft)", min_value=1.0, max_value=40.0, value=5.0, step=0.5)
    with sc2:
        def_l = 7.0 if "Left Oonchi" in wall_shape else 3.5
        h_left_ft = st.number_input("Left Unchai (ft)", min_value=1.0, max_value=15.0, value=def_l, step=0.5)
    with sc3:
        def_r = 3.5 if "Left Oonchi" in wall_shape else 7.0
        h_right_ft = st.number_input("Right Unchai (ft)", min_value=1.0, max_value=15.0, value=def_r, step=0.5)
    with sc4:
        depth_in = st.number_input("Gehrai (in)", min_value=6, max_value=36, value=18, step=1)
    avg_h_ft = round((h_left_ft + h_right_ft) / 2.0, 2)
    total_sqft = round(width_ft * avg_h_ft, 2)
    st.info(
        f"📐 Sloped Wall Area (Trapezoid): **{total_sqft} Sq. Ft.** "
        f"(Width {width_ft} ft × Avg Height {avg_h_ft} ft | Left {h_left_ft} ft → Right {h_right_ft} ft)"
    )
else:
    c1, c2, c3 = st.columns(3)
    with c1:
        width_ft = st.number_input("Chaudai (Feet)", min_value=1.0, max_value=40.0, value=5.0, step=0.5)
    with c2:
        height_ft = st.number_input("Unchai / Length (Feet)", min_value=1.0, max_value=15.0, value=7.0, step=0.5)
    with c3:
        depth_in = st.number_input("Gehrai / Box Ht (Inch)", min_value=6, max_value=36, value=18, step=1)
    h_left_ft = height_ft
    h_right_ft = height_ft
    total_sqft = round(width_ft * height_ft, 2)
    st.info(f"📐 Total Front / Plan Area: **{total_sqft} Sq. Ft.** ({width_ft} ft × {height_ft} ft)")

default_drawers = 0 if "Bina Box" in furniture_type else 2
default_shelves = 0 if "Bina Box" in furniture_type else 2

with st.expander("⚙️ Darwaze, Drawers, Shelves aur Khuli Side Adjust Karein"):
    ea1, ea2 = st.columns(2)
    with ea1:
        num_doors_override = st.number_input(
            "Darwaze / Shutters (0 = Auto)",
            min_value=0, max_value=12, value=0, step=1,
            help="0 chhodne par app width ke hisaab se khud sahi ginti chunta hai."
        )
    with ea2:
        num_drawers = st.number_input("Drawers (Droj)", min_value=0, max_value=16, value=default_drawers, step=1)
    eb1, eb2 = st.columns(2)
    with eb1:
        num_shelves = st.number_input("Ply Shelves (Bina Box mein 0)", min_value=0, max_value=15, value=default_shelves, step=1)
    with eb2:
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
    placeholder="Jaise: 15 inch ke darwaze, left side mein 3 droj, switchboard khula rakhna hai..."
)

# --- 8. Automatic Size & Naap Blueprint Section ---
st.divider()
st.subheader("📐 2. Darwaze, Droj & Shelf Size Plan (Carpenter Naap)")

size_plan = calculate_size_plan(
    width_ft, h_left_ft, h_right_ft, depth_in,
    furniture_type, wall_shape, num_shelves, num_drawers,
    num_doors_override=num_doors_override
)

with st.container(border=True):
    st.markdown("**🚪 Darwaze / Bay Sizes**")
    for l in size_plan["door_lines"]:
        st.write(f"• {l}")

    st.markdown("**🗄️ Droj (Drawers) Size — 1\" Channel Clearance Samet**")
    for l in size_plan["drawer_lines"]:
        st.write(f"• {l}")

    st.markdown("**📚 Shelf Heights (Floor Se Naap)**")
    for l in size_plan["shelf_lines"]:
        st.write(f"• {l}")

    st.markdown("**📏 Main Zones (Desk / Rod / Plinth / Loft)**")
    for l in size_plan["zone_lines"]:
        st.write(f"• {l}")

st.caption("*Note: Yeh standard carpenter calculation hai — site par 1/2\"–1\" sahul/plumb margin rakh kar final cutting karein.*")

# --- 9. Material Estimate Section ---
st.divider()
st.subheader("🪵 3. Andazan Material Estimate (8x4 ft Sheets)")

est = calculate_sheets(
    width_ft, h_left_ft, h_right_ft, depth_in, furniture_type,
    num_shelves=num_shelves, num_drawers=num_drawers, open_sides=open_sides
)

def fmt_buy(val):
    return "Zaroorat nahi" if val <= 0 else f"Khareedein: {math.ceil(val)}"

m1, m2, m3, m4 = st.columns(4)
m1.metric(est["ply_label"], f"{est['ply_19']:.1f} Sh", fmt_buy(est["ply_19"]), delta_color="off")
m2.metric(est["back_label"], f"{est['back_ply']:.1f} Sh", fmt_buy(est["back_ply"]), delta_color="off")
m3.metric("Outer Mica", f"{est['outer_mica']:.1f} Sh", fmt_buy(est["outer_mica"]), delta_color="off")
m4.metric("Inner Mica", f"{est['inner_mica']:.1f} Sh", fmt_buy(est["inner_mica"]), delta_color="off")
st.caption(f"*{est['note']}*")

with st.expander("🔍 Sheet Calculation Ka Sq. Ft. Breakdown Dekhein"):
    for line in est["breakdown"]:
        st.write(f"• {line}")

# --- 10. Rate & Quotation Calculator ---
st.divider()
st.subheader("💰 4. Customer Rate & PDF Quotation")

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

include_sizes_pdf = st.checkbox("PDF mein Darwaze, Droj & Shelf Sizes (Naap Table) bhi jodein", value=True)

base_amount = int(total_sqft * rate_per_sqft)
total_amount = base_amount + extra_hardware
st.success(f"💵 **Total Estimate: ₹{total_amount:,}**  (Area: {total_sqft} sq.ft × ₹{rate_per_sqft} + Extra ₹{extra_hardware:,})")

pdf_bytes = create_quotation_pdf(
    shop_name, shop_phone, customer_name, furniture_name, style_theme, wall_shape,
    width_ft, h_left_ft, h_right_ft, depth_in, total_sqft, work_mode,
    rate_per_sqft, base_amount, extra_hardware, total_amount, extra_notes,
    size_plan["flat_summary"], include_sizes_pdf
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
ht_wa = f"Left {h_left_ft} ft / Right {h_right_ft} ft (Sloped)" if is_sloped_wall else f"{h_left_ft} ft"
whatsapp_text = f"""{greeting}
Aapke kaam ka estimate niche diya gaya hai:

• Kaam: {furniture_name}
• Wall Shape: {wall_shape}
• Size: {width_ft} ft (W) x {ht_wa} | Gehrai: {depth_in} in
• Area: {total_sqft} Sq. Ft.
• Type: {work_mode}
• Rate: ₹{rate_per_sqft} / Sq. Ft.
• Basic Amount: ₹{base_amount:,}
• Extra: ₹{extra_hardware:,}
-----------------------------
*Total Estimate: ₹{total_amount:,}*"""

with st.expander("📋 WhatsApp Text Copy karein"):
    st.code(whatsapp_text, language=None)

# --- 11. AI Design Generator (4 Locked Prompts) ---
st.divider()
st.subheader("✨ 5. AI Design Plan + 4 Alag 3D / Blueprint Prompts")
st.warning(
    "⚠️ **Zaroori:** Gemini mein prompt paste karte waqt apni **original diwar ki photo bhi zaroor attach karein**—"
    "bina photo ke koi bhi AI tirchi diwar ka exact angle nahi dekh sakta."
)

slope_rule = get_slope_description(wall_shape, h_left_ft, h_right_ft, width_ft)

if st.button("✨ Design Plan + 4 Locked Prompts Banayein", type="primary", use_container_width=True):
    if image is None:
        st.warning("⚠️ Pehle upar diwar ki photo upload karein.")
    elif not api_key:
        st.warning("⚠️ Left side menu (Sidebar) mein apni Gemini API Key daalein.")
    else:
        status_box = st.empty()
        try:
            client = genai.Client(api_key=api_key)
            models_to_try = [primary_model.strip()]
            if backup_model.strip():
                models_to_try.append(backup_model.strip())

            ai_prompt = f"""
Tum ek expert Indian Furniture Designer aur Master Carpenter ho.
Uploaded diwar ki photo ko bahut dhyan se dekho:
- Diwar ki exact shape dekho (staircase slope left-to-right ya right-to-left, corner, khacha/aala, khidki, switchboard, pillar).
- Clutter, washing machine, plastic chair, bags, cylinder sab note karo.

Customer ki Naap aur Rules:
- Item: {furniture_name}
- Wall Shape: {wall_shape}
- EXACT GEOMETRY RULE (HAR PROMPT MEIN ZAROOR LIKHO): {slope_rule}
- Width: {width_ft} ft | Left Height: {h_left_ft} ft | Right Height: {h_right_ft} ft | Depth: {depth_in} inch
- Automatic Carpenter Sizes: {size_plan["prompt_size_block"]}
- Style (Option 1): {style_theme}
- Khaas zaroorat: {extra_notes if extra_notes else "Koi extra note nahi"}

Pehle in 3 Hinglish sections mein practical jawaab do:

### 1. Is Diwar ke Liye Best Design & Fitment Tip
Photo ke hisaab se batao ki staircase slope/niche/switchboard ke saath {furniture_name} kaise fit hoga.

### 2. Carpenter Cutting & Size Blueprint (Exact Feet/Inch)
Ek clean Hinglish markdown table do jisme: Part Name (Darwaze, Droj, Shelves, Desk/Rod/Loft), Size (Chaudai × Unchai × Gehrai inch mein), aur Floor se Height likhi ho.

### 3. Color, Mica & Hardware Suggestions
2 best mica combinations aur sahi hinges/channel/track tips.

Aakhir mein BILKUL in exact 4 marker pairs ke beech 4 SELF-CONTAINED English prompts likho.
CRITICAL RULES:
- HAR prompt (Option 1, Option 2, Interior, AND Blueprint) ke andar "{slope_rule}" wali geometry aur exact width/heights/door/drawer/shelf sizes zaroor shaamil karo taaki kabhi bhi tirchi diwar par seedhi rectangular unit na bane!
- Quotes mat lagana aur markers bilkul aise hi likhna:

<<<PROMPT_EXT_1>>>
(Exterior Option 1 - Closed View in {style_theme}: Photorealistic edit of the exact uploaded photo, preserving exact wall outline, staircase slope, floor tiles, surrounding room, and lighting while replacing clutter with the {furniture_name} strictly following the wall geometry, left/right heights, and specified door/drawer counts.)
<<<END_EXT_1>>>

<<<PROMPT_EXT_2>>>
(Exterior Option 2 - Different Color/Finish Look: Photorealistic edit of the exact uploaded photo with a DIFFERENT trendy laminate/fluted/woodgrain + warm LED finish. MUST repeat the exact same sloped/niche/wall geometry, left/right heights, and exact door/drawer layout as Option 1 — NEVER straighten or flatten a sloped wall into a rectangle.)
<<<END_EXT_2>>>

<<<PROMPT_INTERIOR>>>
(Interior Open/Cutaway Structure View: Photorealistic edit showing the EXACT same {furniture_name} strictly fitted to the exact same wall slope/geometry with ALL doors/shutters wide open or removed, clearly displaying every drawer—some pulled open—exact shelf heights from floor, partitions, and soft warm cabinet lighting.)
<<<END_INTERIOR>>>

<<<PROMPT_BLUEPRINT>>>
(2D Front Elevation Technical Carpenter Drawing: A clean white-background flat front-elevation architectural CAD drawing showing the EXACT wall shape/slope outline with clear dimension arrows and text labels in feet and inches for: total width {width_ft} ft, left height {h_left_ft} ft, right height {h_right_ft} ft, each door bay width & height, every drawer size, and every shelf height from floor.)
<<<END_BLUEPRINT>>>
"""

            response, used_model = call_gemini_with_retry(
                client, models_to_try, [ai_prompt, image], status_box, max_retries=3
            )
            raw_text = response.text or ""

            p1, rem = extract_block(raw_text, "PROMPT_EXT_1", "END_EXT_1")
            p2, rem = extract_block(rem, "PROMPT_EXT_2", "END_EXT_2")
            p3, rem = extract_block(rem, "PROMPT_INTERIOR", "END_INTERIOR")
            p4, rem = extract_block(rem, "PROMPT_BLUEPRINT", "END_BLUEPRINT")

            rem = re.sub(r"\n#{1,4}\s*$", "", rem).strip()

            st.session_state.ai_design_text = rem
            st.session_state.prompt_ext_1 = p1
            st.session_state.prompt_ext_2 = p2
            st.session_state.prompt_interior = p3
            st.session_state.prompt_blueprint = p4

            st.success(f"✅ Naap Plan aur 4 Locked Prompts Taiyaar Hain! (Model: {used_model})")

        except Exception as e:
            err_msg = str(e)
            if "503" in err_msg or "UNAVAILABLE" in err_msg.upper():
                st.error("⚠️ Google ka server abhi busy hai (503). 1–2 minute baad dobara try karein.")
            else:
                st.error(f"Error aa gaya: {err_msg}")

# --- Saved Output Display ---
if st.session_state.ai_design_text:
    st.markdown(st.session_state.ai_design_text)

if any([st.session_state.prompt_ext_1, st.session_state.prompt_ext_2, st.session_state.prompt_interior, st.session_state.prompt_blueprint]):
    st.info(
        "Use karne ka sahi tareeka: **1, 2 aur 3** wale prompts ke saath apni **original diwar ki photo Gemini mein upload karein**. "
        "**4 (Blueprint Drawing)** bina photo ke bhi sidha paste kar sakte hain."
    )

if st.session_state.prompt_ext_1:
    st.subheader("1️⃣ Bahar ka Look — Design 1 (Wall Shape Locked)")
    st.code(textwrap.fill(st.session_state.prompt_ext_1, width=72), language=None)

if st.session_state.prompt_ext_2:
    st.subheader("2️⃣ Bahar ka Look — Design 2 (Alag Color + Same Slope Locked)")
    st.code(textwrap.fill(st.session_state.prompt_ext_2, width=72), language=None)

if st.session_state.prompt_interior:
    st.subheader("3️⃣ Andar ka Structure (Khule Darwaze: Shelf & Droj Naap Samet)")
    st.code(textwrap.fill(st.session_state.prompt_interior, width=72), language=None)

if st.session_state.prompt_blueprint:
    st.subheader("4️⃣ 2D Naap Blueprint Drawing (Inch/Feet Labels ke Saath)")
    st.code(textwrap.fill(st.session_state.prompt_blueprint, width=72), language=None)
