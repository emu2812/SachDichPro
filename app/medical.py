"""Chuyen nganh Y te - tu dien Anh-Viet va bao ve thuat ngu.

Nguyen tac dich sach y khoa (sai mot chu co the nguy hiem):
  1. Ten thuoc, lieu luong, don vi, ma ICD, cong thuc hoa hoc:
     KHONG BAO GIO duoc dich sai - giu nguyen 100% bang placeholder.
  2. Thuat ngu y khoa: dich theo tu dien chuan truoc, khong de may
     dich tu doan mo (vd: "stroke" phai la "dot quy", khong phai "cu don").
  3. Chu viet tat: mo rong nghia o lan xuat hien dau tien.
  4. So thap phan trong lieu luong: giu dau cham, khong doi thanh dau
     phay kieu Viet (0.62 mg ma thanh 0,62 mg la sai lieu).
"""

import re

# ------------------------------------------------------------------ tu dien
# Anh (khoa) -> Viet. Sap xep theo nhom de de bao tri / nguoi dung bo sung.
MEDICAL_GLOSSARY = {
    # --- giai phau ---
    "heart": "tim",
    "brain": "não",
    "liver": "gan",
    "kidney": "thận",
    "lung": "phổi",
    "lungs": "phổi",
    "stomach": "dạ dày",
    "intestine": "ruột",
    "small intestine": "ruột non",
    "large intestine": "ruột già",
    "colon": "đại tràng",
    "pancreas": "tuyến tụy",
    "spleen": "lách",
    "gallbladder": "túi mật",
    "thyroid gland": "tuyến giáp",
    "thyroid": "tuyến giáp",
    "adrenal gland": "tuyến thượng thận",
    "pituitary gland": "tuyến yên",
    "ovary": "buồng trứng",
    "testis": "tinh hoàn",
    "uterus": "tử cung",
    "bladder": "bàng quang",
    "prostate": "tuyến tiền liệt",
    "bone": "xương",
    "muscle": "cơ",
    "joint": "khớp",
    "nerve": "thần kinh",
    "spinal cord": "tủy sống",
    "blood vessel": "mạch máu",
    "artery": "động mạch",
    "vein": "tĩnh mạch",
    "capillary": "mao mạch",
    "skin": "da",
    "eye": "mắt",
    "ear": "tai",
    "nose": "mũi",
    "throat": "họng",
    "tongue": "lưỡi",
    "tooth": "răng",
    "chest": "ngực",
    "abdomen": "bụng",
    "pelvis": "khung chậu",
    "neck": "cổ",
    "shoulder": "vai",
    "elbow": "khuỷu tay",
    "wrist": "cổ tay",
    "hip": "hông",
    "knee": "đầu gối",
    "ankle": "mắt cá chân",
    # --- he co quan ---
    "cardiovascular system": "hệ tim mạch",
    "respiratory system": "hệ hô hấp",
    "digestive system": "hệ tiêu hóa",
    "nervous system": "hệ thần kinh",
    "endocrine system": "hệ nội tiết",
    "immune system": "hệ miễn dịch",
    "musculoskeletal system": "hệ cơ xương khớp",
    "urinary system": "hệ tiết niệu",
    "reproductive system": "hệ sinh sản",
    "circulatory system": "hệ tuần hoàn",
    "lymphatic system": "hệ bạch huyết",
    # --- benh ---
    "diabetes": "đái tháo đường",
    "diabetes mellitus": "đái tháo đường",
    "hypertension": "tăng huyết áp",
    "hypotension": "hạ huyết áp",
    "cancer": "ung thư",
    "tumor": "khối u",
    "tumour": "khối u",
    "infection": "nhiễm trùng",
    "inflammation": "viêm",
    "fever": "sốt",
    "pain": "đau",
    "disease": "bệnh",
    "syndrome": "hội chứng",
    "disorder": "rối loạn",
    "heart failure": "suy tim",
    # v1.6.6 (dich offline): thuat ngu tim mach/than co trong bo do that
    # ma mo hinh offline dich sai khi khong co tu dien (do 22/11/2026:
    # "Diastolic dysfunction" -> "Rối loạn tâm thu" = NGUOC nghia,
    # "creatinine clearance" -> "giấy phép creatinine").
    "diastolic dysfunction": "rối loạn chức năng tâm trương",
    "systolic dysfunction": "rối loạn chức năng tâm thu",
    "ventricular filling": "đổ đầy thất",
    "left ventricle": "thất trái",
    "right ventricle": "thất phải",
    "left atrium": "nhĩ trái",
    "right atrium": "nhĩ phải",
    "left atrial pressure": "áp lực nhĩ trái",
    "cardiac output": "cung lượng tim",
    "creatinine clearance": "độ thanh thải creatinin",
    "renal function": "chức năng thận",
    "serum potassium": "kali huyết thanh",
    "potassium": "kali",
    "peripheral edema": "phù ngoại biên",
    "edema": "phù",
    "dyspnea": "khó thở",
    "echocardiography": "siêu âm tim",
    "beta-blockers": "thuốc chẹn beta",
    "starting dose": "liều khởi đầu",
    "maximum tolerated dose": "liều tối đa dung nạp được",
    # Do that offline: "titration" -> "bộ ngực", "titrated" -> "được cấy".
    "titration": "chỉnh liều",
    "titrated": "được chỉnh liều",
    "kidney failure": "suy thận",
    "liver failure": "suy gan",
    "respiratory failure": "suy hô hấp",
    "stroke": "đột quỵ",
    "heart attack": "nhồi máu cơ tim",
    "myocardial infarction": "nhồi máu cơ tim",
    "pneumonia": "viêm phổi",
    "tuberculosis": "lao",
    "hepatitis": "viêm gan",
    "cirrhosis": "xơ gan",
    "asthma": "hen suyễn",
    "allergy": "dị ứng",
    "anemia": "thiếu máu",
    "anaemia": "thiếu máu",
    "leukemia": "bệnh bạch cầu",
    "lymphoma": "u lympho",
    "arthritis": "viêm khớp",
    "osteoarthritis": "thoái hóa khớp",
    "rheumatoid arthritis": "viêm khớp dạng thấp",
    "osteoporosis": "loãng xương",
    "epilepsy": "động kinh",
    "migraine": "đau nửa đầu",
    "depression": "trầm cảm",
    "anxiety": "lo âu",
    "schizophrenia": "tâm thần phân liệt",
    "alzheimer's disease": "bệnh Alzheimer",
    "parkinson's disease": "bệnh Parkinson",
    # fix45 final S4 (G3 m-9): ten benh/nghiem phap mang ten nguoi - dang Viet chuan
    "parkinson disease": "bệnh Parkinson",
    "alzheimer disease": "bệnh Alzheimer",
    "parkinsonism": "hội chứng Parkinson",
    "coombs test": "nghiệm pháp Coombs",
    "direct coombs test": "nghiệm pháp Coombs trực tiếp",
    "indirect coombs test": "nghiệm pháp Coombs gián tiếp",
    "mendelian inheritance": "di truyền theo Mendel",
    "obesity": "béo phì",
    "malnutrition": "suy dinh dưỡng",
    "dehydration": "mất nước",
    "sepsis": "nhiễm trùng huyết",
    "shock": "sốc",
    "coma": "hôn mê",
    "fracture": "gãy xương",
    "wound": "vết thương",
    "burn": "bỏng",
    "ulcer": "loét",
    "rash": "phát ban",
    "swelling": "sưng",
    "bleeding": "chảy máu",
    "blood clot": "cục máu đông",
    "embolism": "thuyên tắc",
    "thrombosis": "huyết khối",
    "aneurysm": "phình mạch",
    "hernia": "thoát vị",
    "cataract": "đục thủy tinh thể",
    "glaucoma": "tăng nhãn áp",
    "chronic": "mạn tính",
    "acute": "cấp tính",
    "benign": "lành tính",
    "malignant": "ác tính",
    "metastasis": "di căn",
    "remission": "thuyên giảm",
    "relapse": "tái phát",
    "chronic kidney disease": "bệnh thận mạn",
    "chronic obstructive pulmonary disease": "bệnh phổi tắc nghẽn mạn tính",
    "coronary artery disease": "bệnh động mạch vành",
    "urinary tract infection": "nhiễm trùng đường tiết niệu",
    # --- trieu chung ---
    "cough": "ho",
    "shortness of breath": "khó thở",
    "chest pain": "đau ngực",
    "headache": "đau đầu",
    "dizziness": "chóng mặt",
    "nausea": "buồn nôn",
    "vomiting": "nôn",
    "diarrhea": "tiêu chảy",
    "diarrhoea": "tiêu chảy",
    "constipation": "táo bón",
    "fatigue": "mệt mỏi",
    "weakness": "yếu",
    "numbness": "tê",
    "tingling": "cảm giác kiến bò",
    "itching": "ngứa",
    "sore throat": "đau họng",
    "abdominal pain": "đau bụng",
    "back pain": "đau lưng",
    "palpitations": "hồi hộp đánh trống ngực",
    "sweating": "đổ mồ hôi",
    "loss of appetite": "chán ăn",
    "weight loss": "sụt cân",
    "insomnia": "mất ngủ",
    "seizure": "cơn co giật",
    "signs and symptoms": "dấu hiệu và triệu chứng",
    # --- chan doan / dieu tri ---
    "diagnosis": "chẩn đoán",
    "differential diagnosis": "chẩn đoán phân biệt",
    "prognosis": "tiên lượng",
    "treatment": "điều trị",
    "therapy": "liệu pháp",
    "prevention": "phòng ngừa",
    "screening": "sàng lọc",
    "monitoring": "theo dõi",
    "follow-up": "tái khám",
    "surgery": "phẫu thuật",
    "operation": "ca mổ",
    "biopsy": "sinh thiết",
    "endoscopy": "nội soi",
    "colonoscopy": "nội soi đại tràng",
    "ultrasound": "siêu âm",
    "x-ray": "chụp X-quang",
    "magnetic resonance imaging": "chụp cộng hưởng từ",
    "computed tomography": "chụp cắt lớp vi tính",
    "blood test": "xét nghiệm máu",
    "urine test": "xét nghiệm nước tiểu",
    "vaccination": "tiêm chủng",
    "blood transfusion": "truyền máu",
    "dialysis": "lọc máu",
    "chemotherapy": "hóa trị",
    "radiotherapy": "xạ trị",
    "radiation therapy": "xạ trị",
    "transplant": "ghép",
    "anesthesia": "gây mê",
    "anaesthesia": "gây mê",
    "clinical trial": "thử nghiệm lâm sàng",
    "randomized controlled trial": "thử nghiệm lâm sàng ngẫu nhiên có đối chứng",
    "placebo": "giả dược",
    "double-blind": "mù đôi",
    "meta-analysis": "phân tích gộp",
    "systematic review": "tổng quan hệ thống",
    "evidence-based medicine": "y học dựa trên bằng chứng",
    "standard of care": "tiêu chuẩn chăm sóc",
    "informed consent": "sự đồng ý có hiểu biết",
    "risk factor": "yếu tố nguy cơ",
    "mortality rate": "tỷ lệ tử vong",
    "morbidity": "tỷ lệ mắc bệnh",
    "prevalence": "tỷ lệ hiện mắc",
    "incidence": "tỷ lệ mới mắc",
    "discharge": "xuất viện",
    "admission": "nhập viện",
    "emergency": "cấp cứu",
    "intensive care": "chăm sóc tích cực",
    "intensive care unit": "khoa hồi sức tích cực",
    # --- thuoc ---
    "antibiotic": "kháng sinh",
    "analgesic": "thuốc giảm đau",
    "anti-inflammatory": "chống viêm",
    "antiviral": "kháng vi-rút",
    "antifungal": "kháng nấm",
    "vaccine": "vắc-xin",
    "insulin": "insulin",
    "anticoagulant": "thuốc chống đông",
    "antihypertensive": "thuốc hạ huyết áp",
    "diuretic": "thuốc lợi tiểu",
    "beta-blocker": "thuốc chẹn beta",
    "corticosteroid": "corticosteroid",
    "sedative": "thuốc an thần",
    "antidepressant": "thuốc chống trầm cảm",
    "antihistamine": "thuốc kháng histamine",
    "non-steroidal anti-inflammatory drug": "thuốc chống viêm không steroid",
    "dose": "liều",
    "dosage": "liều lượng",
    "side effect": "tác dụng phụ",
    "adverse effect": "tác dụng không mong muốn",
    "overdose": "quá liều",
    "drug interaction": "tương tác thuốc",
    "prescription": "đơn thuốc",
    "over-the-counter": "không kê đơn",
    # --- xet nghiem / chi so ---
    "blood pressure": "huyết áp",
    "heart rate": "nhịp tim",
    "temperature": "nhiệt độ",
    "respiratory rate": "nhịp thở",
    "oxygen saturation": "độ bão hòa oxy",
    "blood sugar": "đường huyết",
    "blood glucose": "đường huyết",
    "cholesterol": "cholesterol",
    "hemoglobin": "huyết sắc tố",
    "haemoglobin": "huyết sắc tố",
    "white blood cell": "bạch cầu",
    "red blood cell": "hồng cầu",
    "platelet": "tiểu cầu",
    "plasma": "huyết tương",
    "serum": "huyết thanh",
    "urine": "nước tiểu",
    "stool": "phân",
    "sputum": "đờm",
    "body mass index": "chỉ số khối cơ thể",
    "glomerular filtration rate": "mức lọc cầu thận",
    # --- chuyen khoa ---
    "cardiology": "tim mạch",
    "neurology": "thần kinh",
    "oncology": "ung bướu",
    "pediatrics": "nhi khoa",
    "paediatrics": "nhi khoa",
    "obstetrics": "sản khoa",
    "gynecology": "phụ khoa",
    "gynaecology": "phụ khoa",
    "psychiatry": "tâm thần",
    "dermatology": "da liễu",
    "ophthalmology": "mắt",
    "orthopedics": "chấn thương chỉnh hình",
    "orthopaedics": "chấn thương chỉnh hình",
    "radiology": "chẩn đoán hình ảnh",
    "pathology": "giải phẫu bệnh",
    "pharmacology": "dược lý",
    "internal medicine": "nội khoa",
    "emergency medicine": "cấp cứu",
    "anesthesiology": "gây mê hồi sức",
    "infectious disease": "truyền nhiễm",
    "nephrology": "thận",
    "hepatology": "gan mật",
    "endocrinology": "nội tiết",
    "hematology": "huyết học",
    "haematology": "huyết học",
    "immunology": "miễn dịch",
    "clinical immunology": "miễn dịch học lâm sàng",
    "rheumatology": "thấp khớp",
    "gastroenterology": "tiêu hóa",
    "pulmonology": "hô hấp",
    "urology": "tiết niệu",
    "dentistry": "nha khoa",
    "nutrition": "dinh dưỡng",
    # --- vi sinh ---
    "pathogen": "mầm bệnh",
    "bacteria": "vi khuẩn",
    "virus": "vi-rút",
    "fungus": "nấm",
    "parasite": "ký sinh trùng",
    # --- mien dich (fix45 p3b, do that wintest interior_200 offline:
    # "Primary immunodeficiencies" -> "Các triệu chứng tự miễn dịch chính",
    # "pneumococcal vaccines" -> "vắc xin phế thải", "Absent in IgA deficiency"
    # -> "Thiếu vắng ở IgA"). KHONG dua cum co y "thieu hut" vao day: tu dien
# thay truoc khi dich -> kiem dich nguoc mat chu "deficiency" cua ban goc,
# bao nham "them y phu dinh" (do that p3b). ---
    "primary immunodeficiency": "suy giảm miễn dịch nguyên phát",
    "primary immunodeficiencies": "suy giảm miễn dịch nguyên phát",
    "severe combined immunodeficiency": "suy giảm miễn dịch kết hợp nặng",
    "common variable immunodeficiency": "suy giảm miễn dịch biến thiên phổ biến",
    "immunodeficiency": "suy giảm miễn dịch",
    "immunodeficiencies": "suy giảm miễn dịch",
    "pneumococcal vaccines": "vắc-xin phế cầu",
    "pneumococcal vaccine": "vắc-xin phế cầu",
    "pneumococcal": "phế cầu",
    "tetanus": "uốn ván",
    "haematopoietic stem cell transplantation": "ghép tế bào gốc tạo máu",
    "hematopoietic stem cell transplantation": "ghép tế bào gốc tạo máu",
    "immunoglobulin replacement": "liệu pháp thay thế immunoglobulin",
    "subcutaneous infusion": "truyền dưới da",
    "trough levels": "nồng độ đáy",
    "trough level": "nồng độ đáy",
    "full blood count": "công thức máu toàn bộ",
    "live vaccines": "vắc-xin sống",
    "live vaccine": "vắc-xin sống",
    "trough igg levels": "nồng độ IgG đáy",
    "serum immunoglobulins": "immunoglobulin huyết thanh",
    # fix45 p3c (do that OPUS syn_table: "Huyết thanh Nồng độ miễn dịch",
    # "hơn hai triệu chứng viêm phổi", "Sự thoái hóa của việc sản xuất")
    "serum immunoglobulin levels": "nồng độ immunoglobulin huyết thanh",
    "reference ranges": "khoảng tham chiếu",
    "reference range": "khoảng tham chiếu",
    "episodes of": "đợt",
    "antibody production": "sản xuất kháng thể",
    "presents with": "có biểu hiện",
    "immunoglobulins": "immunoglobulin",
    "absent in": "không có ở",
    "serum igg": "IgG huyết thanh",
    "serum iga": "IgA huyết thanh",
    "serum igm": "IgM huyết thanh",
    "serum ige": "IgE huyết thanh",
    "complete blood count": "công thức máu toàn bộ",
    # fix45 p3c (do that OPUS en->vi interior_200, var.log): cum van y khoa
    # chung bi dich sai nghia/mat nghia: "uncommon" -> "phổ biến" (mat phu
    # dinh), "or weekly by ..." -> "hoặc tuần bởi" (mat "hằng"), "is given at"
    # -> "cung cấp", "present with recurrent" -> "xuất hiện thường xuyên".
    "uncommon": "ít gặp",
    "recurrent": "tái phát",
    "present with": "có biểu hiện",
    "weekly": "hằng tuần",
    "intravenously": "tiêm tĩnh mạch",
    "subcutaneously": "tiêm dưới da",
    "is given at": "được dùng với liều",
    "are given at": "được dùng với liều",
}

# FIXEYE-4 (FULLREAD 01/12, G1 v2 that - Google dich sai IM LANG thuat ngu mien dich hoc):
# thuat ngu CHAT = Google dich mac dinh SAI nghia y khoa (anergy -> "di ung", toxoid -> "doc to",
# titre -> "tieu de", parenteral -> "tiem tinh mach", cowpox -> "dau mua", ectopic -> "ngoai tu
# cung"...). Chi tap nay (+ cum >= 2 tu) duoc dich lai voi placeholder khi ban dich thieu; con thieu
# sau khi dich lai -> TO VANG. Tu don thong dung KHONG con bi che (xem translator._gloss_enforceable).
MEDICAL_STRICT = {
    "reticular dysgenesis": "loạn sản lưới",
    "anergy": "vô ứng",
    "t-cell anergy": "vô ứng tế bào T",
    "toxoid": "giải độc tố",
    "toxoids": "giải độc tố",
    "tetanus toxoid": "giải độc tố uốn ván",
    "nonself": "không phải bản thân",
    "non-self": "không phải bản thân",
    "self and nonself": "bản thân và không phải bản thân",
    "parenteral": "ngoài đường tiêu hóa",
    "per oral": "qua đường uống",
    "cowpox": "đậu bò",
    "aerodigestive tract": "đường hô hấp - tiêu hóa trên",
    "aerodigestive tracts": "đường hô hấp - tiêu hóa trên",
    "ectopic": "lạc chỗ",
    "granulysin": "granulysin",
    "inoculation injury": "tổn thương do kim đâm",
    "titre": "hiệu giá",
    "titres": "hiệu giá",
    "titer": "hiệu giá",
    "titers": "hiệu giá",
    "secretory component": "thành phần tiết",
    "fusion protein": "protein dung hợp",
    "complement activation": "hoạt hóa bổ thể",
    "complement system": "hệ thống bổ thể",
    "complement components": "các thành phần bổ thể",
    "complement fixation": "cố định bổ thể",
    "complement cascade": "dòng thác bổ thể",
    "humanized": "được nhân hóa",
    "distal limb weakness": "yếu phần xa các chi",
    "reverse transcriptase": "enzyme phiên mã ngược",
    "regulatory t cells": "tế bào T điều hòa",
    "host factors": "yếu tố vật chủ",
    "target cell": "tế bào đích",
    "target cells": "tế bào đích",
    "pore-forming": "tạo lỗ",
    "immunological synapse": "synapse miễn dịch",
    "chronic persistent hepatitis": "viêm gan mạn tồn tại",
    "chronic active hepatitis": "viêm gan mạn hoạt động",
    "killed vaccines": "vắc xin bất hoạt",
    "killed vaccine": "vắc xin bất hoạt",
    "pentameric": "dạng pentamer",
    "trimer": "trimer",
    "trimerizes": "trime hóa",
    "trimerize": "trime hóa",
    "anti-influenza": "kháng cúm",
    "relapsing–remitting": "tái phát - thuyên giảm",
    "relapsing-remitting": "tái phát - thuyên giảm",
    "hemato-immunoablation": "triệt đoạn miễn dịch - tạo máu",
    "inflammatory bowel disease": "bệnh viêm ruột",
    "insulin-dependent diabetes mellitus": "đái tháo đường phụ thuộc insulin",
    "guillain–barré syndrome": "hội chứng Guillain–Barré",
    "guillain-barré syndrome": "hội chứng Guillain–Barré",
    "nerve conduction studies": "nghiên cứu dẫn truyền thần kinh",
    "liver biopsy": "sinh thiết gan",
    "naive repertoire": "kho tế bào naive",
}
MEDICAL_GLOSSARY.update(MEDICAL_STRICT)

# FIXEYE-4: NHAN NGAN dung 1 minh (nhan hinh / tieu de cot, Anh -> Viet): Google dich tu don khong
# ngu canh sai nghia ("Target cell" -> "Ô đích", "Nucleus" -> "hạt nhân", "Secretory" -> "thư ký",
# "Pentamer" -> "ngũ giác", "Titre" -> "Tiêu đề", "Healing" -> "Chữa bệnh", "Carrier" -> "Người vận
# chuyển"). Chi ap khi CA khoi dung bang nhan nay.
EN_VI_LABELS = {
    "target cell": "Tế bào đích", "target cells": "Tế bào đích", "nucleus": "Nhân tế bào",
    "secretory": "Dạng tiết", "pentamer": "Pentamer (ngũ phân)", "dimer": "Dimer (nhị phân)",
    "monomer": "Monomer (đơn phân)", "trimer": "Trimer (tam phân)", "titre": "Hiệu giá", "titer": "Hiệu giá",
    "healing": "Khỏi bệnh", "host factors": "Yếu tố vật chủ", "carrier": "Người mang mầm bệnh",
    "human subclasses": "Phân lớp ở người", "subclasses": "Phân lớp", "serum level": "Nồng độ huyết thanh",
    "half-life": "Thời gian bán thải", "placental transfer": "Qua nhau thai", "membrane": "Màng",
    "cytoplasm": "Bào tương", "mitochondrion": "Ty thể", "mitochondria": "Ty thể", "apoptosis": "Apoptosis (chết theo chương trình)",
    "effector cell": "Tế bào hiệu ứng", "effector cells": "Tế bào hiệu ứng", "infection": "Nhiễm trùng",
    "bid": "Bid", "bax": "Bax", "bak": "Bak", "fadd": "FADD", "fasl": "FasL", "fasr": "FasR",
    "perforin": "Perforin", "granzyme": "Granzyme", "caspase": "Caspase", "apoptosome": "Apoptosome",
    "time": "Thời gian", "weeks": "Tuần", "months": "Tháng", "years": "Năm", "symptoms": "Triệu chứng",
    "recovery": "Hồi phục", "cirrhosis": "Xơ gan", "carcinoma": "Ung thư biểu mô",
}

# fix45 p3b: TIEU DE COT bang xet nghiem (o bang chi co dung cum nay). Dich
# may 1 tu khong ngu canh: "Test" -> "Thử", "Interpretation" -> "Giải thích".
# Chi ap khi CA O dung bang cum (khong dung trong cau van).
MEDICAL_TABLE_HEADERS = {
    "test": "Xét nghiệm",
    "tests": "Xét nghiệm",
    "investigation": "Xét nghiệm",
    "normal range": "Giá trị bình thường",
    "reference range": "Khoảng tham chiếu",
    "reference ranges": "Khoảng tham chiếu",
    "interpretation": "Ý nghĩa",
    "result": "Kết quả",
    "results": "Kết quả",
    "units": "Đơn vị",
    "unit": "Đơn vị",
    # fix45 p3c (do that wintest syn_table, OPUS that): "Class" -> "Hạng"
    # (sai: lop immunoglobulin), "Half-life" -> "Nửa đời".
    "class": "Lớp",
    "half-life": "Thời gian bán thải",
    "half life": "Thời gian bán thải",
    "range": "Khoảng giá trị",
    "parameter": "Chỉ số",
    "value": "Giá trị",
    "values": "Giá trị",
}

# Don vi trong ngoac sau tieu de cot: "Half-life (days)" -> "(ngày)"; don vi
# do (g/L, mmol/L, %) giu nguyen.
_HEADER_UNIT_VI = {
    "days": "ngày", "day": "ngày", "hours": "giờ", "hour": "giờ", "h": "giờ",
    "weeks": "tuần", "week": "tuần", "months": "tháng", "month": "tháng",
    "years": "năm", "year": "năm", "minutes": "phút", "min": "phút",
}


def table_header_vi(text):
    """Tieu de cot bang y khoa -> tieng Viet theo tu dien, hoac None.
    "Half-life (days)" -> "Thời gian bán thải (ngày)"; "Range (g/L)" ->
    "Khoảng giá trị (g/L)". Phan ngoac la don vi do -> giu nguyen."""
    t = " ".join(str(text or "").split()).strip(" :")
    if not t:
        return None
    low = t.lower()
    if low in MEDICAL_TABLE_HEADERS:
        return MEDICAL_TABLE_HEADERS[low]
    m = re.fullmatch(r"(.+?)\s*\(([^()]{1,12})\)", t)
    if not m:
        return None
    base = MEDICAL_TABLE_HEADERS.get(m.group(1).lower().strip())
    if base is None:
        return None
    unit = m.group(2).strip()
    if unit.lower() in _HEADER_UNIT_VI:
        unit = _HEADER_UNIT_VI[unit.lower()]
    elif not re.fullmatch(r"[A-Za-zµμ%/0-9.^·\-]+", unit):
        return None
    return f"{base} ({unit})"

# fix45 p3c (do that wintest interior_200, chuoi offline that): o "Y in X"
# cua bang xet nghiem dich may ra SAI NGHIA - "Low in HIV infection" ->
# "Nhiễm trùng HIV thấp" (= nhiem trung HIV muc do thap), "Absent in IgA
# deficiency" -> "Thiếu hụt IgA Không có ở" (VinAI) / bi tu choi (OPUS).
# O bang chi gom DUNG mau "<muc do> in <tinh trang>" -> dung khuon dich co
# dinh: "<Mức độ> <khi|trong> <tình trạng>"; phan <tinh trang> lay tu dien
# (MEDICAL_CELL_TERMS / MEDICAL_GLOSSARY / chu viet tat giu nguyen) hoac do
# may dich rieng (cum ngan, khong con chu "in" gay nham).
MEDICAL_CELL_LEADS = {
    "low": "Thấp",
    "high": "Cao",
    "raised": "Tăng",
    "elevated": "Tăng",
    "increased": "Tăng",
    "reduced": "Giảm",
    "decreased": "Giảm",
    "absent": "Không có",
    "present": "Có",
    "normal": "Bình thường",
    "undetectable": "Không phát hiện được",
    "positive": "Dương tính",
    "negative": "Âm tính",
}
# Tinh trang hay gap trong o bang (KHONG dua vao MEDICAL_GLOSSARY: cum co y
# "thieu hut" thay truoc khi dich lam kiem dich nguoc bao nham - xem tren).
MEDICAL_CELL_TERMS = {
    "hiv infection": "nhiễm HIV",
    "hiv": "nhiễm HIV",
    "iga deficiency": "thiếu hụt IgA",
    "igg deficiency": "thiếu hụt IgG",
    "igm deficiency": "thiếu hụt IgM",
    "antibody deficiency": "thiếu hụt kháng thể",
    "iron deficiency": "thiếu sắt",
    "pregnancy": "mang thai",
    "renal failure": "suy thận",
    "kidney failure": "suy thận",
    "liver failure": "suy gan",
    "heart failure": "suy tim",
    "liver disease": "bệnh gan",
    "kidney disease": "bệnh thận",
    "sepsis": "nhiễm khuẩn huyết",
    "bacterial infection": "nhiễm khuẩn",
    "viral infection": "nhiễm vi-rút",
    "dehydration": "mất nước",
    "malnutrition": "suy dinh dưỡng",
    "anaemia": "thiếu máu",
    "anemia": "thiếu máu",
    "myeloma": "u tủy",
    "multiple myeloma": "đa u tủy xương",
    "nephrotic syndrome": "hội chứng thận hư",
    "newborns": "trẻ sơ sinh",
    "infants": "trẻ nhũ nhi",
    "children": "trẻ em",
    "adults": "người lớn",
    "the elderly": "người cao tuổi",
}
_CELL_RE = re.compile(r"^\s*(" + "|".join(MEDICAL_CELL_LEADS) + r")\s+in\s+(.+?)\s*\.?\s*$", re.IGNORECASE)
# tinh trang bat dau bang cac tu nay -> "khi" (Thấp khi nhiễm HIV); con lai "trong"
_CELL_WHEN_RE = re.compile(r"^(?:nhiễm|thiếu|suy|mang thai|mất|dùng|bệnh|hội chứng)", re.IGNORECASE)


def table_cell_template(text):
    """O bang "<muc do> in <tinh trang>" -> (lead_vi, tinh_trang_goc) hoac None.
    Chi khop CA O dung mau (khong dung cho cau van)."""
    m = _CELL_RE.match(text or "")
    if not m or len(m.group(2).split()) > 5:
        return None
    return MEDICAL_CELL_LEADS[m.group(1).lower()], m.group(2).strip()


def table_cell_term(cond):
    """Tinh trang trong o bang -> tieng Viet theo tu dien, hoac None (can may
    dich). Chu viet tat (>= 2 chu HOA: CVID, SCID) giu nguyen."""
    c = (cond or "").strip()
    low = c.lower()
    if low in MEDICAL_CELL_TERMS:
        return MEDICAL_CELL_TERMS[low]
    if low in MEDICAL_GLOSSARY:
        return MEDICAL_GLOSSARY[low]
    if re.fullmatch(r"[A-Z][A-Z0-9-]{1,9}", c) and sum(ch.isupper() for ch in c) >= 2:
        return c
    return None


def compose_table_cell(lead_vi, cond_vi):
    """'Thấp' + 'nhiễm HIV' -> 'Thấp khi nhiễm HIV'; 'Thấp' + 'CVID' -> 'Thấp trong CVID'."""
    cond_vi = re.sub(r"\s*\([^)]*\)", "", cond_vi or "").strip()  # bo mo rong viet tat
    if not cond_vi:
        return None
    if cond_vi[:1].isupper() and not re.match(r"[A-Z][A-Z0-9-]+\b", cond_vi):
        cond_vi = cond_vi[:1].lower() + cond_vi[1:]
    joiner = "khi" if _CELL_WHEN_RE.match(cond_vi) else "trong"
    return f"{lead_vi} {joiner} {cond_vi}"


# ------------------------------------------------------------------ viet tat
MEDICAL_ABBR = {
    "BP": "huyết áp",
    "HR": "nhịp tim",
    "RR": "nhịp thở",
    "ECG": "điện tâm đồ",
    "EKG": "điện tâm đồ",
    "EEG": "điện não đồ",
    "MRI": "chụp cộng hưởng từ",
    "CT": "chụp cắt lớp vi tính",
    "CBC": "công thức máu",
    "WBC": "bạch cầu",
    "RBC": "hồng cầu",
    "Hb": "huyết sắc tố",
    "Hct": "dung tích hồng cầu",
    "BUN": "urê máu",
    "GFR": "mức lọc cầu thận",
    "BMI": "chỉ số khối cơ thể",
    "COPD": "bệnh phổi tắc nghẽn mạn tính",
    "CHF": "suy tim sung huyết",
    "MI": "nhồi máu cơ tim",
    "CVA": "tai biến mạch máu não",
    "DM": "đái tháo đường",
    "HTN": "tăng huyết áp",
    "DVT": "huyết khối tĩnh mạch sâu",
    "PE": "thuyên tắc phổi",
    "ARDS": "hội chứng suy hô hấp cấp",
    "ICU": "khoa hồi sức tích cực",
    "ER": "khoa cấp cứu",
    "OR": "phòng mổ",
    "NPO": "nhịn ăn uống",
    "PRN": "khi cần",
    "BID": "ngày 2 lần",
    "TID": "ngày 3 lần",
    "QID": "ngày 4 lần",
    "QD": "ngày 1 lần",
    "PO": "đường uống",
    "IV": "đường tĩnh mạch",
    "IM": "đường tiêm bắp",
    "SC": "đường tiêm dưới da",
    "SL": "đường dưới lưỡi",
    "CNS": "hệ thần kinh trung ương",
    "GI": "tiêu hóa",
    "GU": "tiết niệu - sinh dục",
    "ENT": "tai mũi họng",
    "OB": "sản khoa",
    "GYN": "phụ khoa",
    "Dx": "chẩn đoán",
    "Tx": "điều trị",
    "Rx": "đơn thuốc",
    "Hx": "tiền sử",
    "Sx": "triệu chứng",
    "Pt": "bệnh nhân",
    "SOB": "khó thở",
    "DOE": "khó thở khi gắng sức",
    "N/V": "buồn nôn/nôn",
    "F/U": "tái khám",
    "WNL": "trong giới hạn bình thường",
    "NKDA": "không dị ứng thuốc đã biết",
    "ASA": "aspirin",
    "NSAID": "thuốc chống viêm không steroid",
    "ACE": "men chuyển angiotensin",
    "ARB": "thuốc chẹn thụ thể angiotensin",
    "CCB": "thuốc chẹn kênh canxi",
    "PPI": "thuốc ức chế bơm proton",
    "SSRI": "thuốc ức chế tái hấp thu serotonin có chọn lọc",
    "HRT": "liệu pháp thay thế hormone",
    "D/C": "ngưng / xuất viện",
    "STAT": "ngay lập tức",
    "CPR": "hồi sức tim phổi",
    "AED": "máy khử rung tim ngoài tự động",
    "ABG": "khí máu động mạch",
    "CRP": "protein phản ứng C",
    "ESR": "tốc độ lắng máu",
    "LFT": "xét nghiệm chức năng gan",
    "RFT": "xét nghiệm chức năng thận",
    "TSH": "hormone kích thích tuyến giáp",
    "HDL": "cholesterol tốt",
    "LDL": "cholesterol xấu",
    "HIV": "vi-rút gây suy giảm miễn dịch ở người",
    # fix45 p3b (do that interior_200 offline: "Low in CVID" -> "Thấp trong lòng đất")
    "CVID": "suy giảm miễn dịch biến thiên phổ biến",
    "SCID": "suy giảm miễn dịch kết hợp nặng",
    "AIDS": "hội chứng suy giảm miễn dịch mắc phải",
    "TB": "lao",
    "UTI": "nhiễm trùng đường tiết niệu",
    "URI": "nhiễm trùng đường hô hấp trên",
    "GERD": "trào ngược dạ dày - thực quản",
    "IBS": "hội chứng ruột kích thích",
    "IBD": "bệnh viêm ruột",
    "CKD": "bệnh thận mạn",
    "AKI": "tổn thương thận cấp",
    "DIC": "đông máu rải rác trong lòng mạch",
    "DNR": "không hồi sức",
    "CABG": "bắc cầu động mạch vành",
    "PCI": "can thiệp mạch vành qua da",
    "CXR": "X-quang ngực",
}

# ------------------------------------------------------------------ giu nguyen
# Cum Latin / viet tat Latin thuong giu nguyen trong sach y khoa
LATIN_KEEP = {
    "in vivo",
    "in vitro",
    "in situ",
    "in utero",
    "post mortem",
    "ante mortem",
    "per os",
    "per se",
    "et al.",
    "ad hoc",
    "post hoc",
    "a priori",
    "a posteriori",
    "in toto",
    "in extremis",
    "status quo",
    "de novo",
    "in flagrante",
    "modus operandi",
    "corpus callosum",
    "vena cava",
    "foramen magnum",
    "cauda equina",
    "dura mater",
    "pia mater",
    "arachnoid mater",
    "linea alba",
    "tabes dorsalis",
}

# Duoi ten thuoc pho bien -> nhan dien ten thuoc de bao ve
DRUG_SUFFIXES = (
    "pril",
    "sartan",
    "olol",
    "dipine",
    "statin",
    "mycin",
    "cillin",
    "oxacin",
    "floxacin",
    "prazole",
    "tidine",
    "sone",
    "olone",
    "mab",
    "nib",
    "vir",
    "cycline",
    "conazole",
    "zepam",
    "zolam",
    "done",
    "triptan",
    "gliflozin",
    "gliptin",
    "tide",
    "parin",
    "xaban",
    "plase",
    "lukast",
    "nazole",
    "pamil",
    "sarin",
    "trel",
    "vastatin",
    # fix45 p3 (do that h6h9: labetalol -> "laetalol"/"thí nghiệm",
    # hydrochlorothiazide -> "hydrochlorothide" qua dich offline vi _is_drug
    # khong nhan ra -> khong che, cong kiem khong bat). Goc INN cua WHO
    # (INN stems, "The use of stems in the selection of INN"): chi goc DAI /
    # dac trung, khong goc trung tu thuong (vd "-azine" -> "magazine": bo).
    "alol",
    "ilol",
    "thiazide",
    "tizide",
    "semide",
    "prilat",
    "nercept",
    "bercept",
    "tacept",
    "micin",
    "azole",
    "virine",
    "glutide",
    "glinide",
    "glitazone",
    "gatran",
    "teplase",
    "terol",
    "tropium",
    "setron",
    "afil",
    "ciclib",
    "platin",
    "taxel",
    "rubicin",
    "mustine",
    "barbital",
    "caine",
    "profen",
    "fenac",
    "coxib",
    "oxicam",
    "dronate",
    "fibrate",
    "lutamide",
    "relix",
    "pramine",
    "triptyline",
    "oxetine",
    "apine",
    "peridone",
    "penem",
    "bactam",
    "fungin",
    "quine",
    "vudine",
    "nidazole",
    "dazole",
    "ximab",
    "zumab",
    "mumab",
    "kinra",
    "parib",
    "rafenib",
    "lisib",
    "tecan",
    "trexate",
    "azosin",
    "osin",
    "onide",
    "asone",
    "olone",
    "cort",
    "alazine",
    "actone",
    "pamide",
    "thromycin",
    "floxin",
)
# Muoi / ten hoa sinh Latin GIU NGUYEN trong van ban y khoa tieng Viet
# (do that heavy/raw/dbg_vinai_gate_reasons.log: cong kiem tu choi oan
# "angiotensin / succinate / troponin" - ban dich VinAI DUNG). Duoc che nhu
# KHONG tinh la "chu chua dich" (offline_quality._keep_words). Khong dua vao
# _is_drug: ban dich Phap/Viet doi chinh ta hop le (aldostérone, hydroclorid).
LATIN_SUBSTANCES = frozenset(
    {
        "angiotensin", "aldosterone", "renin", "troponin", "succinate", "tartrate",
        "maleate", "besylate", "besilate", "mesylate", "mesilate", "fumarate",
        "hydrochloride", "hyclate", "bromide", "citrate", "gluconate", "sulfate",
        "bilirubin", "albumin", "ferritin", "transferrin", "fibrinogen", "thrombin",
        "glucagon", "cortisol", "prolactin", "procalcitonin", "myoglobin",
        "immunoglobulin", "interleukin", "interferon", "erythropoietin", "creatinine",
        "lipase", "amylase", "dopamine", "noradrenaline", "norepinephrine",
        "acetylcholine", "serotonin", "histamine", "oxytocin", "vasopressin",
        # fix45 final S4 (do that S4/gate/refs_before.log: ban DUNG "cầu disulfide",
        # "viêm thận lupus", "bổ sung vitamin D" bi bao "còn chữ chưa dịch") - day la
        # dang VIET chuan trong sach y khoa, giu nguyen la dung.
        "disulfide", "disulphide", "lupus", "vitamin", "glycoprotein",
    }
)
COMMON_DRUGS = {
    "paracetamol",
    "acetaminophen",
    "ibuprofen",
    "aspirin",
    "amoxicillin",
    "metformin",
    "omeprazole",
    "atorvastatin",
    "losartan",
    "amlodipine",
    "azithromycin",
    "ciprofloxacin",
    "prednisolone",
    "dexamethasone",
    "insulin",
    "morphine",
    "diazepam",
    "furosemide",
    "warfarin",
    "heparin",
    "adrenaline",
    "epinephrine",
    "penicillin",
    "cephalexin",
    "doxycycline",
    "clindamycin",
    "vancomycin",
    "gentamicin",
    "salbutamol",
    "montelukast",
    "levothyroxine",
    "hydrocortisone",
    # fix45 p3: thuoc hay gap khong co goc INN dac trung
    "sacubitril", "clopidogrel", "ticagrelor", "prasugrel", "digoxin", "amiodarone",
    "dobutamine", "atropine", "ketamine", "propofol", "fentanyl",
    "tramadol", "codeine", "naloxone", "nitroglycerin", "isosorbide", "allopurinol",
    "colchicine", "tacrolimus", "ciclosporin", "cyclosporine", "mycophenolate",
    "azathioprine", "hydroxychloroquine", "rifampicin", "isoniazid", "pyrazinamide",
    "ethambutol", "cotrimoxazole", "trimethoprim", "ceftriaxone", "cefuroxime",
    "cefazolin", "ceftazidime", "cefotaxime", "linezolid", "colistin", "glibenclamide",
    "gliclazide", "glimepiride", "carbamazepine", "levetiracetam", "phenytoin",
    "valproate", "lamotrigine", "gabapentin", "pregabalin", "haloperidol",
    "sertraline", "citalopram", "escitalopram", "bisoprolol", "carvedilol", "nebivolol",
    "torasemide", "torsemide", "bumetanide", "chlorthalidone", "eplerenone",
    "ivabradine", "ranolazine", "rivaroxaban", "apixaban", "dabigatran", "enoxaparin",
    "alteplase", "tenecteplase", "oseltamivir",
}

# Don vi co ban + hau to ghep TUY Y ("/kg", "/L", "/day"): "10 ml/kg",
# "2.5 mg/kg/day", "5.0 mmol/L" deu duoc bao ve nguyen cum thay vi
# chi bao ve phan don vi ngan ("10 ml" + "/kg" de tran - loi that gap).
_UNITS = r"(?:mg|g|mcg|µg|ug|ng|kg|mL|ml|L|dL|IU|U|units?|mmol|µmol|umol|mEq|mmHg|bpm|%|°C|°F|cm|mm|m|Hz)"
# fix45 p3d (do that wintest real_book_scan300, VinAI): lieu PHOI HOP "49/51 mg",
# "97/103 mg" (sacubitril/valsartan), "875/125 mg" - truoc chi slot "51 mg" ->
# may dich viet "49 / 51 mg" -> E-NUM-01 loai ca doan 13 dong. Slot ca cum.
DOSAGE_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?(?:/\d+(?:[.,]\d+)?)?\s*(?:[-–—]\s*\d+(?:[.,]\d+)?\s*)?"
    + _UNITS
    + r"(?:\s*/\s*[A-Za-z]+){0,2}\b",
    re.IGNORECASE,
)
DECIMAL_RE = re.compile(r"\b\d+[.,]\d+\b")
RANGE_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*[-–—]\s*\d+(?:[.,]\d+)?\b")
# ICD-10 (A00.0) + ICD-11 (1A00 - so + chu + 2 so) + huyet ap 120/80
ICD_RE = re.compile(r"\b(?:[A-Z]\d{2}(?:\.\d{1,3})?|\d[A-Z]\d{2}(?:\.\d{1,3})?)\b")
BP_RE = re.compile(r"\b\d{2,3}/\d{2,3}\s*mmHg\b", re.IGNORECASE)
FORMULA_RE = re.compile(
    r"\b(?:NaCl|KCl|CaCl2|MgSO4|NaHCO3|H2SO4|HNO3|HCl|NaOH|KOH|NH3|CH4|C2H5OH|H2O|CO2|O2|N2|C6H12O6|CaCO3|Na2CO3)\b"
)
# COVID-19, vitamin D3, vitamin B12: ten rieng y khoa can giu nguyen.
COVID_RE = re.compile(r"\bCOVID-19\b", re.IGNORECASE)
VITAMIN_RE = re.compile(r"\bvitamin\s+[A-Z]\d*\b", re.IGNORECASE)

# Dinh dang placeholder __SD0__ (SD = SachDich). Duoc chon vi may dich
# giu nguyen no: do that live voi dich vu online, "__SD1__ __SD0__" tra ve
# nguyen ven. Dinh dang cu dung ky tu rieng PUA (\ue000..\ue001) bi
# dich vu online boc mat chi con lai chu so -> "amoxicillin 500 mg" thanh
# "1 vien 0" (loi that gap o test e2e).
SLOT_OPEN, SLOT_CLOSE = "__SD", "__"
# Cac tien to du phong cho truong hop doan goc DA CHUA dang slot
# (vd sach viet ve chinh placeholder '__SD0__'): choose_slot_prefix
# chon tien to khong xuat hien trong doan de key bao ve khong bao gio
# trung literal goc (C-2, sua tan goc - khong phai tieu thu/va lai).
SLOT_PREFIXES = ("__SD", "__SX", "__SY", "__SZ", "__SQ", "__SW", "__SV", "__SU")
_SLOT_LENIENT_RE = re.compile(
    "__(" + "|".join(p[2:] for p in SLOT_PREFIXES) + r")\s*(\d+)\s*__", re.IGNORECASE
)


def choose_slot_prefix(text):
    """Chon tien to placeholder KHONG xuat hien trong text goc (C-2).

    Mac dinh '__SD'; neu text da chua dang '__SD<n>__' (ke ca lech
    dang '__SD 0__', '__sd0__') thi doi sang tien to khac. Key bao ve
    sinh ra sau do khong the trung bat ky literal nao trong text nen
    luc khoi phuc literal goc khong bao gio bi thay bang gia tri bao
    ve (mat chu, nhan doi lieu). Kiem tra khong phan biet hoa/thuong.
    """
    for prefix in SLOT_PREFIXES:
        if not re.search(re.escape(prefix) + r"\s*\d+\s*__", text or "", re.IGNORECASE):
            return prefix
    return SLOT_PREFIXES[0]  # khong the xay ra: can ca 8 tien to


# Tu thuong ket thuc bang hau to thuoc (M7): "overdone" (lam qua /
# nau qua), "eventide" (hoang hon)... - KHONG phai ten thuoc. Hau to
# "done"/"tide" van giu de bat thuoc that (methadone, semaglutide);
# chi loai tru cac tu thuong da do duoc. Thien ve bao ve (slot thua
# vo hai hon bo sot ten thuoc) nen danh sach nay chi gom tu chac chan.
_NONDRUG_WORDS = frozenset(
    {
        "overdone",
        "underdone",
        "undone",
        "outdone",
        "well-done",
        "eventide",
        "yuletide",
        "noontide",
        "springtide",
        "marocaine",
        "gravir",
        "ravir",
        "provolone",
        "persone",
        "johnsone",
        "kestrel",
        "minstrel",
        "wastrel",
        "condone",
        "bastide",
    }
)


def _is_drug(word):
    w = word.lower().strip(".,;:()[]")
    if w in _NONDRUG_WORDS:
        return False
    # fix45 p3: tu thuong trung goc INN (do tren tu dien eng/fra cua
    # Tesseract - /tmp/dawg/hits.txt): tinh tu Phap "-icaine" (américaine),
    # dong tu Phap "-rvir/-uvir" (servir, assouvir), sterol (cholesterol).
    if w.endswith(("icaine", "rvir", "uvir", "sterol")):
        return False
    if w in COMMON_DRUGS:
        return True
    return any(w.endswith(suf) and len(w) > len(suf) + 2 for suf in DRUG_SUFFIXES)


def protect_medical_text(text, slots=None, slot_open=None):
    """Thay the can bao ve bang placeholder truoc khi dich.
    Tra ve (text_da_bao_ve, slots: {placeholder: gia_tri_goc}).
    Nhan them dict slots co san de danh so placeholder tiep tuc -
    tranh trung key khi bao ve nhieu chuyen nganh trong cung 1 doan.
    slot_open: tien to do choose_slot_prefix(text goc) chon - mac dinh
    '__SD'; truyen dung tien to de key khong trung literal goc."""
    if slots is None:
        slots = {}
    slot_open = slot_open or SLOT_OPEN

    def _slot(value):
        key = f"{slot_open}{len(slots)}{SLOT_CLOSE}"
        slots[key] = value
        return key

    def _sub(pattern, s):
        return pattern.sub(lambda m: _slot(m.group(0)), s)

    out = text
    out = _sub(FORMULA_RE, out)  # cong thuc hoa hoc
    out = _sub(BP_RE, out)  # huyet ap 120/80 mmHg (truoc DOSAGE_RE)

    # m4: huyet ap khong kem don vi ("Blood pressure 120/80") - chi
    # bao ve phan so khi co ngu canh "blood pressure / huyet ap / BP"
    # dung truoc (so tran "120/80" mot minh co the la ty le). Chi
    # slot PHAN SO, giu nguyen cum ngu canh de dich binh thuong.
    def _bp_ctx_sub(m):
        return m.group(1) + _slot(m.group(2))

    out = re.sub(
        r"\b(blood pressure|huyet ap|huyết áp|BP)\s*[:\-]?\s*(\d{2,3}/\d{2,3})\b",
        _bp_ctx_sub,
        out,
        flags=re.IGNORECASE,
    )
    out = _sub(DOSAGE_RE, out)  # lieu luong + don vi
    out = _sub(DECIMAL_RE, out)  # so thap phan (giu dau cham)
    out = _sub(RANGE_RE, out)  # khoang gia tri
    out = _sub(ICD_RE, out)  # ma ICD-10 / ICD-11
    out = _sub(COVID_RE, out)  # COVID-19
    out = _sub(VITAMIN_RE, out)  # vitamin D3, vitamin B12
    # Chu viet tat y khoa (OR/ER/BP...): bao ve TRUOC khi dich vi may
    # dich rat de dich "OR" thanh "hoac". Chi khop chu hoa nguyen tu.
    for abbr in sorted(MEDICAL_ABBR, key=len, reverse=True):
        # FIX-F9: khong che tu dinh gach+cach vao tu sau ("X- dependent") - cat tu ghep.
        out = re.sub(r"\b" + re.escape(abbr) + r"\b(?![-\u2010]\s+[a-z])", lambda m: _slot(m.group(0)), out)
    # Cum Latin giu nguyen - thay TAT CA lan xuat hien, khong chi lan dau.
    # BAT BUOC co ranh gioi tu (?<!\w)/(?!\w): khong co ranh gioi thi
    # "per se" khop giua "hyper sensitive" ("hy__SD0__nsitive"),
    # "in situ" khop giua "main situation", "a priori" khop giua
    # "a prioritized" - placeholder che doi tu, may dich de lam mat
    # phan con lai cua tu. (Khong dung \b: cum ket thuc bang dau cham
    # nhu "et al." se khong khop duoc vi sau "." khong co ranh gioi.)
    for phrase in sorted(LATIN_KEEP, key=len, reverse=True):
        pat = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", re.IGNORECASE)
        out = pat.sub(lambda m: _slot(m.group(0)), out)

    # Ten thuoc (tu don)
    def _drug_sub(m):
        word = m.group(0)
        # FIX-F9 (F8 G1 Bang 5.7 "__SD0__- dependent diabetes"): ten thuoc dinh gach (+cach)
        # vao tu thuong sau = tu ghep -> KHONG che (placeholder cat tu ghep, Google dao tu).
        if re.match(r"[-\u2010]\s*[a-z]", m.string[m.end():m.end() + 3]):
            return word
        return _slot(word) if _is_drug(word) else word

    out = re.sub(r"\b[A-Za-z][A-Za-z\-]{3,}\b", _drug_sub, out)
    return out, slots


def restore_protected_text(text, slots):
    """Khoi phuc phan da bao ve. May dich doi khi chen khoang trang vao
    giua placeholder ('__SD 0__') hoac viet thuong hoa ('__sd0__') lam
    khoi phuc chinh xac that bai - khoi phuc 'khoan dung' bang 1 regex.

    CHI 1 LAN DUY NHAT (single-pass, C-2): gia tri khoi phuc co the
    trung hinh dang slot (vd literal goc '__SD0__' khi tien to mac
    dinh trung doan) - replace() lap lai tung key se thay the ca gia
    tri vua khoi phuc (literal goc bien mat, lieu bi nhan doi). re.sub
    1 lan khong quet lai phan da thay nen gia tri khoi phuc duoc giu
    nguyen. Mau khoan dung khop moi tien to trong SLOT_PREFIXES va ca
    key chinh xac, nen khong can vong replace rieng. Dang khong phai
    key trong slots (literal goc) duoc giu nguyen."""
    if not slots or "__" not in (text or ""):
        return text

    def _rep(m):
        try:
            # int() de '__SD007__' cung ve dung slot '__SD7__'.
            key = f"__{m.group(1).upper()}{int(m.group(2))}__"
        except Exception:
            return m.group(0)
        return slots.get(key, m.group(0))

    return _SLOT_LENIENT_RE.sub(_rep, text)


def apply_medical_glossary(text, glossary=None):
    """Dich thuat ngu y khoa theo tu dien TRUOC khi gui may dich.
    Khop cum dai truoc, khong phan biet hoa/thuong, giu nguyen
    chu cai dau cau (neu tu goc viet hoa thi dich cung viet hoa)."""
    g = dict(MEDICAL_GLOSSARY)
    if glossary:
        g.update({k.lower(): v for k, v in glossary.items()})
    # Cum dai truoc de "heart failure" thang "suy tim" chu khong phai "tim that bai"
    # "type 2 diabetes" / "diabetes type 2" -> "đái tháo đường típ 2": thuat
    # ngu Viet dat PHAN LOAI SAU ten benh (dich tung chu ra "type 2 đái tháo
    # đường" -> may dich thanh "loại 2 đái tháo đường" - sai trat tu, do that
    # M2M100 22/11/2026). Ap chung cho moi "<benh> type N" trong tu dien.
    _type_n = r"type\s+([0-9]+|I{1,3}|IV)"
    for term in sorted(g, key=len, reverse=True):
        vi = g[term]
        pat = re.compile(
            r"(?:\b" + _type_n + r"\s+)?\b" + re.escape(term) + r"\b(?:,?\s+" + _type_n + r"\b)?",
            re.IGNORECASE,
        )

        def _rep(m, vi=vi):
            orig = m.group(0)
            n = m.group(1) or m.group(2)
            out = f"{vi} típ {n.upper()}" if n else vi
            if orig[:1].isupper():
                return out[:1].upper() + out[1:]
            return out

        text = pat.sub(_rep, text)
    return text


# Viet tat mo rong SAI khi dung o nghia khac - phai bo qua lan xuat
# hien do (khong mo rong nua ma chuyen sang lan sau):
# - "IV" sau Stage/Grade/Type/Class la so La Ma ("Stage IV"), khong
#   phai duong truyen tinh mach.
# - "PO" truoc "Box" la hop thu buu dien ("PO Box"), khong phai duong uong.
# C1: ham nay chay tren BAN DICH TIENG VIET (translator.py goi sau
# khi dich) nen guard phai hieu ca tieng Viet: tu dung truoc "IV"
# luc nay la "doan" (Giai doan IV), "do" (Cap do IV), "loai", "chuong",
# "phan", "nhom", "muc", "hang" - va tu dung sau "PO" co the la "Hop".
# Pattern lay tu cung phai nhan chu co dau ([^\W\d_], khong phai
# [A-Za-z] - truoc day "doan" chi khop duoc chu "n" nen guard khong
# bao gio kich hoat tren ban dich).
_AMBIGUOUS_ALLCAPS = {"OR", "IV", "PO"}  # trong van ban TOAN CHU HOA
_ROMAN_PREV = {
    "stage",
    "grade",
    "type",
    "class",
    "phase",
    "chapter",
    "part",
    "group",
    "level",
    "doan",
    "đoạn",
    "do",
    "độ",
    "loai",
    "loại",
    "chuong",
    "chương",
    "phan",
    "phần",
    "nhom",
    "nhóm",
    "muc",
    "mức",
    "hang",
    "hạng",
    "dang",
    "dạng",
    "bac",
    "bậc",
}  # truoc "IV" dang so La Ma (EN + VI)
_OR_ROOM_PREV = {"in", "the", "to", "at", "from", "trong", "tại", "tai", "ở", "o"}
_OR_ROOM_NEXT = {"time", "nurse", "staff", "schedule", "suite", "room", "phòng", "phong"}


def _expand_one_abbr(text, abbr, meaning, allcaps):
    """Mo rong lan xuat hien dau tien HOP LE cua 1 viet tat."""
    if allcaps and abbr in _AMBIGUOUS_ALLCAPS:
        # Van ban toan chu hoa: "OR" thuong la lien tu "hoac", "IV" la
        # so La Ma, "PO" la hop thu - mo rong la sai nghia.
        return text
    pat = re.compile(r"\b" + re.escape(abbr) + r"\b")
    for m in pat.finditer(text):
        # FIXEYE-4 (G1 v2 that): KHONG mo rong khi viet tat da duoc dinh nghia ngay truoc trong
        # ngoac "secretory component (SC)" -> "(SC (đường tiêm dưới da))", hay la 1 phan cua ten
        # "HIV-1" -> "HIV (vi-rút ...)-1", "CD4-" / "-SC".
        _pv = text[: m.start()][-1:]
        _nx = text[m.end():][:1]
        if _pv == "(" and _nx == ")":
            continue
        if _nx in ("-", "\u2010", "\u2011", "\u2013") or _nx.isdigit() or _pv in ("-", "\u2010", "\u2011"):
            continue
        if abbr == "IV":
            prev = re.search(r"([^\W\d_]+)\s*$", text[: m.start()])
            if prev and prev.group(1).lower() in _ROMAN_PREV:
                continue  # so La Ma: bo qua lan nay, xet lan sau
        if abbr == "PO":
            nxt = re.match(r"\s*([^\W\d_]+)", text[m.end() :])
            if nxt and nxt.group(1).lower() in ("box", "hộp", "hop"):
                continue  # hop thu buu dien: bo qua lan nay
        if abbr == "OR":
            # C1: "OR" giua 2 ve ("drug A OR drug B") la lien tu
            # "hoac", khong phai phong mo - chi mo rong khi ngu canh
            # la phong (truoc: in/the/trong...; sau: time/nurse/...).
            prev = re.search(r"([^\W\d_]+)\s*$", text[: m.start()])
            nxt = re.match(r"\s*([^\W\d_]+)", text[m.end() :])
            prev_ok = bool(prev) and prev.group(1).lower() in _OR_ROOM_PREV
            next_ok = bool(nxt) and nxt.group(1).lower() in _OR_ROOM_NEXT
            if not (prev_ok or next_ok):
                continue
        return text[: m.start()] + f"{abbr} ({meaning})" + text[m.end() :]
    return text


def expand_abbr_first_use(text):
    """Mo rong chu viet tat o lan xuat hien dau: 'ECG' -> 'ECG (dien tam do)'."""
    letters = [c for c in text if c.isalpha()]
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters) if letters else 0.0
    allcaps = upper_ratio > 0.8
    for abbr in sorted(MEDICAL_ABBR, key=len, reverse=True):
        text = _expand_one_abbr(text, abbr, MEDICAL_ABBR[abbr], allcaps)
    return text


def detect_medical_terms(text):
    """Liet ke thuat ngu y khoa tim thay trong doan (de hien thi thong ke).
    Khop theo ranh gioi tu: khong ranh gioi thi "pain" khop giua "Spain",
    "heart" khop giua "heartburn" - thong ke sai."""
    low = text.lower()
    found = sorted(
        {t for t in MEDICAL_GLOSSARY if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", low)},
        key=len,
        reverse=True,
    )
    abbrs = sorted({a for a in MEDICAL_ABBR if re.search(r"\b" + re.escape(a) + r"\b", text)})
    return {"terms": found[:100], "abbrs": abbrs[:50]}


# ------------------------------------------------------------------ fix45 p3c: ten sach tren bia
# "<Ten tac gia>'s <loai sach> of" (chu de sach o dong duoi): Baker and
# Holloway's Essentials of / Harrison's Principles of / Guyton and Hall Textbook
# of. Ten rieng giu nguyen; "and" -> "và".
_BOOK_TYPE_VI = {
    "essentials": "những điều cốt yếu về",
    "principles": "nguyên lý",
    "textbook": "giáo trình",
    "manual": "cẩm nang",
    "handbook": "sổ tay",
    "fundamentals": "cơ sở",
    "atlas": "atlas",
    "review": "ôn tập",
    "guide": "hướng dẫn",
    "practice": "thực hành",
}
_EPONYM_RE = re.compile(
    r"^((?:[A-Z][A-Za-z\-]+)(?:\s+(?:and|AND|&)\s+[A-Z][A-Za-z\-]+)?)(?:['’]S|['’]s)?\s+("
    + "|".join(_BOOK_TYPE_VI) + r")\s+of$",
    re.IGNORECASE,
)


def book_title_eponym_vi(text):
    """'BAKER AND HOLLOWAY'S ESSENTIALS OF' -> 'BAKER VÀ HOLLOWAY – NHỮNG ĐIỀU CỐT
    YẾU VỀ' (giu kieu chu hoa cua dong goc). Khong khop mau -> None."""
    t = (text or "").strip()
    m = _EPONYM_RE.match(t)
    if not m or m.group(1).split()[0].lower() in ("the", "a", "an", "our", "this", "basic", "clinical"):
        return None
    names = re.sub(r"\s+(?:and|AND)\s+", " và ", m.group(1))
    kind = _BOOK_TYPE_VI[m.group(2).lower()]
    out = f"{names} – {kind}"
    letters = [c for c in t if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) >= 0.8 * len(letters):
        return out.upper()
    return out[: len(names) + 3] + kind[:1].upper() + kind[1:]


# ------------------------------------------------------------------ fix45 final S4: thong tin sach (an ban / tap / chuong / phan)
# Do that bia 1.pdf (final/S2b/view/final3_ours_1_title.png): \"SEVENTH EDITION\"
# -> \"PHIÊN BẢN THỨ BẢY\" - \"phiên bản\" la tu PHAN MEM (version). Lan xuat ban
# cua SACH la \"ấn bản\": \"Seventh Edition\" = \"Ấn bản thứ bảy\". KHONG dung
# \"tái bản lần thứ bảy\" cho may dich tu dong: nghia chat cua \"tái bản lần thứ N\"
# la N lan IN LAI (= an ban thu N+1) -> lech 1 lan. Quy tac TAT DINH, giu kieu chu
# (IN HOA / Viet Hoa / thuong) cua dong goc.
_ORD_WORD_VI = {
    "first": "nhất", "second": "hai", "third": "ba", "fourth": "tư", "fifth": "năm",
    "sixth": "sáu", "seventh": "bảy", "eighth": "tám", "ninth": "chín", "tenth": "mười",
    "eleventh": "mười một", "twelfth": "mười hai", "thirteenth": "mười ba",
    "fourteenth": "mười bốn", "fifteenth": "mười lăm", "sixteenth": "mười sáu",
    "seventeenth": "mười bảy", "eighteenth": "mười tám", "nineteenth": "mười chín",
    "twentieth": "hai mươi",
}
_CARD_WORD_VI = {
    "one": "một", "two": "hai", "three": "ba", "four": "bốn", "five": "năm", "six": "sáu",
    "seven": "bảy", "eight": "tám", "nine": "chín", "ten": "mười", "eleven": "mười một",
    "twelve": "mười hai", "thirteen": "mười ba", "fourteen": "mười bốn", "fifteen": "mười lăm",
    "sixteen": "mười sáu", "seventeen": "mười bảy", "eighteen": "mười tám",
    "nineteen": "mười chín", "twenty": "hai mươi",
}
_ORD_NUM = r"(?:[1-9]|1\d|20)(?:st|nd|rd|th)"
_ORD_RX = r"(?:" + "|".join(sorted(_ORD_WORD_VI, key=len, reverse=True)) + r"|" + _ORD_NUM + r")"
_EDITION_KIND_VI = {
    "revised": "ấn bản sửa đổi",
    "updated": "ấn bản cập nhật",
    "expanded": "ấn bản mở rộng",
    "international": "ấn bản quốc tế",
    "student": "ấn bản dành cho sinh viên",
    "special": "ấn bản đặc biệt",
    "new": "ấn bản mới",
    "first": None,  # (xu ly theo so thu tu)
}
_ROMAN_NUM = r"(?:[IVXLC]{1,7}|[ivxlc]{1,7})"
_NUMLIKE = r"(?:\d{1,3}|_{2}S[A-Z]\d{1,3}_{2}|" + _ROMAN_NUM + r"|" + "|".join(sorted(_CARD_WORD_VI, key=len, reverse=True)) + r")"
_EDN = r"(?:edition|ed\.|edn\.?)"
_META_RES = (
    # "SEVENTH EDITION", "7th ed.", "Seventh Revised Edition"
    ("ord_ed", re.compile(r"^(" + _ORD_RX + r")\s+(?:(revised|updated|expanded|international)\s+)?" + _EDN + r"$", re.I)),
    # "Edition 7", "Edition VII"
    ("ed_num", re.compile(r"^edition\s+(" + _NUMLIKE + r")$", re.I)),
    # "REVISED EDITION", "Revised and Updated Edition", "International Edition"
    ("kind_ed", re.compile(r"^(revised|updated|expanded|international|student|special|new)"
                           r"(?:\s+(?:and|&)\s+(updated|expanded|revised))?\s+edition$", re.I)),
    ("vol", re.compile(r"^(?:volume|vol\.)\s*(" + _NUMLIKE + r")$", re.I)),
    ("chap", re.compile(r"^(?:chapter|chap\.)\s*(" + _NUMLIKE + r")$", re.I)),
    ("part", re.compile(r"^part\s+(" + _NUMLIKE + r")$", re.I)),
)
_KIND_PAIR_VI = {
    frozenset({"revised", "updated"}): "ấn bản sửa đổi, cập nhật",
    frozenset({"revised", "expanded"}): "ấn bản sửa đổi, bổ sung",
    frozenset({"updated", "expanded"}): "ấn bản cập nhật, bổ sung",
}


def _ord_vi(tok):
    t = tok.lower()
    if t in _ORD_WORD_VI:
        return _ORD_WORD_VI[t]
    return re.sub(r"(st|nd|rd|th)$", "", t)


def _num_vi(tok):
    t = tok.strip()
    if t.lower() in _CARD_WORD_VI:
        return _CARD_WORD_VI[t.lower()]
    return t  # so A Rap / La Ma giu nguyen


def _case_like(src, vi, lower=False):
    """IN HOA -> IN HOA; con lai: viet hoa chu dau (dong rieng) - tieng Viet
    khong viet hoa moi tu kieu Title Case ('Seventh Edition' -> 'Ấn bản thứ
    bảy'); lower=True (cum nam trong cau) -> chu thuong."""
    core = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", src)  # "20th EDITION": bo duoi so thu tu
    letters = [c for c in core if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) >= 0.8 * len(letters):
        return vi.upper()
    if lower:
        return vi
    return vi[:1].upper() + vi[1:]


def book_metadata_vi(text, lower=False):
    """Dong CHI LA thong tin sach (EN) -> tieng Viet tat dinh, giu kieu chu.
    'SEVENTH EDITION' -> 'ẤN BẢN THỨ BẢY'; '7th ed.' -> 'Ấn bản thứ 7';
    'REVISED EDITION' -> 'ẤN BẢN SỬA ĐỔI'; 'Volume 2' -> 'Tập 2';
    'Chapter 12' -> 'Chương 12'; 'PART IV' -> 'PHẦN IV'. Khong khop -> None
    (cau thuong co 'edition'/'version' KHONG bi dong toi)."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t or len(t) > 60 or "\n" in (text or "").strip():
        return None
    for kind, rx in _META_RES:
        m = rx.match(t)
        if not m:
            continue
        if kind == "ord_ed":
            vi = "ấn bản thứ " + _ord_vi(m.group(1))
            if m.group(2):
                vi += " " + {"revised": "(sửa đổi)", "updated": "(cập nhật)", "expanded": "(mở rộng)",
                             "international": "(quốc tế)"}[m.group(2).lower()]
        elif kind == "ed_num":
            vi = "ấn bản thứ " + _num_vi(m.group(1))
        elif kind == "kind_ed":
            a = m.group(1).lower()
            b = (m.group(2) or "").lower()
            vi = _KIND_PAIR_VI.get(frozenset({a, b})) if b else _EDITION_KIND_VI.get(a)
            if not vi:
                return None
        elif kind == "vol":
            vi = "tập " + _num_vi(m.group(1))
        elif kind == "chap":
            vi = "chương " + _num_vi(m.group(1))
        else:
            vi = "phần " + _num_vi(m.group(1))
        return _case_like(t, vi, lower=lower)
    return None


# Cum "N-th edition" NAM TRONG dong dai hon ("SEVENTH EDITION with website",
# "Adapted from the 3rd edition of ...") -> cap thuat ngu cho dich offline.
_ED_PHRASE_RE = re.compile(
    r"(?<![\w-])(?:" + _ORD_RX + r"(?:\s+(?:revised|updated|expanded|international))?\s+" + _EDN
    + r"|(?:revised|updated|expanded|international)(?:\s+(?:and|&)\s+(?:updated|expanded|revised))?\s+edition)"
    r"(?![\w])",
    re.I,
)


def book_metadata_terms(text):
    """{cum_goc_thuong: ban_dich_vi} cho moi cum an ban trong dong (de dich
    offline ap dung thuat ngu, khong de mo hinh tu doan 'phiên bản')."""
    out = {}
    for m in _ED_PHRASE_RE.finditer(text or ""):
        vi = book_metadata_vi(m.group(0).lower(), lower=True)
        if vi:
            out[m.group(0).lower()] = vi
    return out


_EDITION_SRC_RE = re.compile(r"\bedition|\beditions\b|\bed\.(?=\s|$)|\bedn\b", re.I)
_VERSION_SRC_RE = re.compile(
    r"\bversion|\brelease|\bvariant|\bbuild\b|\bsoftware|\bfirmware|\bupdate[sd]?\b(?!\s+edition)|\bapp\b|\bv\d", re.I
)
_PHIEN_BAN_RE = re.compile(r"(?<![^\W\d_])(phiên bản|Phiên bản|PHIÊN BẢN|Phiên Bản)(?![^\W\d_])")


def fix_edition_wording(src_text, out_text):
    """Hau kiem (moi engine, ke ca Google): ban goc noi ve AN BAN sach ma ban
    dich dung 'phiên bản' (tu phan mem) -> doi dung 'ấn bản', giu kieu chu.
    - Dong goc chi la thong tin sach -> tra ban tat dinh book_metadata_vi.
    - Ban goc co 'version/release/...' -> KHONG dong (khong biet chu nao ung voi chu nao).
    - So 'phiên bản' nhieu hon so 'edition' cua goc -> KHONG dong.
    Tra (out_moi, da_sua: bool)."""
    if not out_text or not src_text or not _PHIEN_BAN_RE.search(out_text):
        return out_text, False
    if not _EDITION_SRC_RE.search(src_text) or _VERSION_SRC_RE.search(src_text):
        return out_text, False
    det = book_metadata_vi(src_text)
    if det:
        return det, det != out_text
    n_src = len(_EDITION_SRC_RE.findall(src_text))
    if len(_PHIEN_BAN_RE.findall(out_text)) > n_src:
        return out_text, False
    rep = {"phiên bản": "ấn bản", "Phiên bản": "Ấn bản", "PHIÊN BẢN": "ẤN BẢN", "Phiên Bản": "Ấn Bản"}
    new = _PHIEN_BAN_RE.sub(lambda m: rep[m.group(1)], out_text)
    return new, new != out_text


# ------------------------------------------------------------------ fix45 final S4 (G3 m-11)
# MOT quy tac don vi cho ban dich ra tieng Viet (moi engine): GIU ky hieu SI (mL, L,
# mg, mmol, U...), CHI dich "min" -> "phút". Do that S2b out_final: syn_formula /
# syn_twocol in "60 mL/min" con real_book(_scan300) in "L/phút" (khong nhat quan).
# Chi sua dung cac don vi co trong BAN GOC ("<don vi>/min", "<so> min") - khong
# dong toi "min" o cho khac (ham min(), "Vitamin").
_MIN_RATE_RE = re.compile(r"(?<![\w/])([A-Za-zµμ]{1,5})\s*/\s*min(?:ute)?\b(?!\w)")
_MIN_NUM_RE = re.compile(r"(\d)\s*(?:min|mins)\b(?![\w/(])")


def fix_vi_minute_unit(src, out):
    """-> (out, so_cho_sua). '60 mL/min' -> '60 mL/phút'; '30 min' -> '30 phút'."""
    if not src or not out or "min" not in out:
        return out, 0
    units = {m.group(1) for m in _MIN_RATE_RE.finditer(src)}
    n = 0

    def _rate(m):
        nonlocal n
        if m.group(1) in units or m.group(1).lower() in {u.lower() for u in units}:
            n += 1
            return f"{m.group(1)}/phút"
        return m.group(0)

    o = _MIN_RATE_RE.sub(_rate, out)
    if _MIN_NUM_RE.search(src):

        def _num(m):
            nonlocal n
            n += 1
            return f"{m.group(1)} phút"

        o = _MIN_NUM_RE.sub(_num, o)
    return o, n
