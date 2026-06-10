import streamlit as st
import google.generativeai as genai
import pandas as pd
import json
import os
from io import BytesIO
import fitz  # PyMuPDF
from PIL import Image
from dotenv import load_dotenv
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side

# Load environment variables from current or parent directory
load_dotenv()
load_dotenv(dotenv_path="../.env")

# --- Configurations ---
st.set_page_config(page_title="مستخرج الفواتير", page_icon="🧾", layout="wide")

st.title("🧾 نظام استخراج بيانات الفواتير الذكي")
st.markdown("قم برفع صور الفواتير أو ملفات PDF وسيتم استخراج البيانات المطلوبة في ملف Excel.")

# API Key handling
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    try:
        api_key = st.secrets["GEMINI_API_KEY"]
    except:
        pass

if not api_key:
    st.error("لم يتم العثور على مفتاح API! يرجى إضافته في إعدادات المنصة (Secrets) أو ملف .env")
    st.stop()

genai.configure(api_key=api_key)
def get_working_model():
    models_to_try = ['gemini-1.5-flash', 'gemini-1.5-pro', 'gemini-1.5-flash-latest', 'gemini-pro-vision', 'gemini-1.0-pro-vision-latest']
    for model_name in models_to_try:
        try:
            m = genai.GenerativeModel(model_name)
            # test the model to see if it exists by getting its info
            # Wait, getting info might not fail until generation. We will just return the list and handle it in the generation step.
            pass
        except Exception:
            pass
    # We will handle fallback in the generation function
    return None

# We'll instantiate the model inside the extract_invoice_data function instead

def pdf_to_images(pdf_bytes):
    """Convert PDF file to a list of PIL Images."""
    images = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            pix = page.get_pixmap(dpi=150)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            images.append(img)
    except Exception as e:
        st.error(f"خطأ في قراءة ملف PDF: {e}")
    return images

def extract_invoice_data(image_or_images):
    """Extract required fields from image(s) using Gemini with model fallback."""
    prompt = """
    قم بتحليل الفاتورة المرفقة واستخراج المعلومات التالية باللغة العربية بدقة عالية:
    1- رقم الفاتورة (Invoice Number)
    2- التاريخ (Date)
    3- الرقم الضريبي (Tax Number)
    4- اسم الشركة اللي اشترينا منها (Company Name / Vendor)
    5- المبلغ شامل الضريبة (Total Amount including tax)

    قم بإرجاع النتيجة بتنسيق JSON فقط وبدون أي نص إضافي وبدون علامات ```json، باستخدام المفاتيح التالية:
    {
      "invoice_number": "",
      "date": "",
      "tax_number": "",
      "company_name": "",
      "total_amount": ""
    }
    إذا لم تجد المعلومة، اترك الحقل فارغاً "".
    """
    
    contents = [prompt]
    if isinstance(image_or_images, list):
        contents.extend(image_or_images)
    else:
        contents.append(image_or_images)

    models_to_try = [
        'gemini-2.5-flash',
        'gemini-1.5-flash', 
        'gemini-1.5-pro', 
        'gemini-1.5-flash-latest', 
        'gemini-pro-vision',
        'gemini-1.0-pro-vision-latest'
    ]
    
    last_error = None
    for model_name in models_to_try:
        try:
            model = genai.GenerativeModel(model_name)
            response = model.generate_content(contents)
            response_text = response.text.strip()
            
            # Remove JSON markdown block if present
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
                
            data = json.loads(response_text)
            return data
        except Exception as e:
            last_error = str(e)
            continue # Try next model
            
    return {"error": f"جميع النماذج فشلت. آخر خطأ: {last_error}", "raw": ""}

uploaded_files = st.file_uploader(
    "ارفع الفواتير هنا (صور أو PDF)", 
    type=["png", "jpg", "jpeg", "pdf"], 
    accept_multiple_files=True
)

if uploaded_files:
    if st.button("استخراج البيانات 🚀"):
        extracted_data_list = []
        
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        for i, file in enumerate(uploaded_files):
            status_text.text(f"جاري معالجة الملف {i+1} من {len(uploaded_files)}: {file.name}")
            
            file_bytes = file.read()
            images_to_process = []
            
            if file.name.lower().endswith(".pdf"):
                images_to_process = pdf_to_images(file_bytes)
            else:
                img = Image.open(BytesIO(file_bytes))
                images_to_process.append(img)
                
            if images_to_process:
                data = extract_invoice_data(images_to_process)
                data["filename"] = file.name # Add filename for reference
                extracted_data_list.append(data)
                
            progress_bar.progress((i + 1) / len(uploaded_files))
            
        status_text.text("تمت المعالجة بنجاح! ✅")
        
        # Process results
        valid_data = []
        for item in extracted_data_list:
            if "error" not in item:
                valid_data.append({
                    "رقم الفاتورة": item.get("invoice_number", ""),
                    "التاريخ": item.get("date", ""),
                    "رقم ضريبي": item.get("tax_number", ""),
                    "اسم المورد": item.get("company_name", ""),
                    "المبلغ الإجمالي": item.get("total_amount", ""),
                    "الشركة": ""
                })
            else:
                st.error(f"حدث خطأ في ملف {item.get('filename')}: {item.get('error')}")
                
        if valid_data:
            st.session_state['extracted_data'] = valid_data
            
if 'extracted_data' in st.session_state and st.session_state['extracted_data']:
    df = pd.DataFrame(st.session_state['extracted_data'])
        
    st.dataframe(df)
    
    # Convert to Excel
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='الفواتير')
        workbook = writer.book
        worksheet = writer.sheets['الفواتير']
        
        # Sheet direction: Right to Left
        worksheet.sheet_view.rightToLeft = True
        
        # Define styles
        header_fill = PatternFill(start_color="5B9BD5", end_color="5B9BD5", fill_type="solid") # Blue
        yellow_fill = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid") # Yellow
        green_fill = PatternFill(start_color="92D050", end_color="92D050", fill_type="solid") # Green
        thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))
        center_alignment = Alignment(horizontal="center", vertical="center")
        
        # Format Headers
        for cell in worksheet[1]:
            cell.fill = header_fill
            cell.font = Font(bold=True)
            cell.alignment = center_alignment
            cell.border = thin_border
            
        # Format Data Rows
        for row in worksheet.iter_rows(min_row=2, max_row=worksheet.max_row, min_col=1, max_col=worksheet.max_column):
            for cell in row:
                if cell.column == 6: # Column F (الشركة)
                    cell.fill = green_fill
                else:
                    cell.fill = yellow_fill
                cell.alignment = center_alignment
                cell.border = thin_border
                
        # Adjust column widths
        worksheet.column_dimensions['A'].width = 18
        worksheet.column_dimensions['B'].width = 15
        worksheet.column_dimensions['C'].width = 20
        worksheet.column_dimensions['D'].width = 35
        worksheet.column_dimensions['E'].width = 18
        worksheet.column_dimensions['F'].width = 15
        
    excel_data = output.getvalue()
    
    st.download_button(
        label="تحميل ملف Excel 📥",
        data=excel_data,
        file_name="الفواتير_المستخرجة.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
