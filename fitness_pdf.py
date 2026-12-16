"""A4 assessment, diet, workout and progress documents, generated from authorized data."""
import os
from io import BytesIO
from xml.sax.saxutils import escape
from flask import current_app
from diet_images import food_photo_path
from fitness_service import MEASURE_LABELS, assessment_snapshot, PREFERENCES
from utils import get_settings

def show(value, suffix=""):
    return "Not recorded" if value is None or value=="" else str(value)+suffix

def member_section(member,trainer=None):
    return dict(title="Member information",rows=[("Member ID",str(member.id)),("Name",member.name),
        ("Mobile",show(member.mobile)),("Trainer",trainer or "Not assigned")])

def assessment_document(assessment):
    snapshot=assessment_snapshot(assessment)
    rows=[("Assessment date",assessment.assessed_on.isoformat()),("Type",assessment.kind.title()),
          ("Age",show(assessment.age)),("Gender",assessment.gender),("Joining date",assessment.joining_date.isoformat())]
    rows += [(label,show(snapshot.get(key))) for key,label in MEASURE_LABELS.items()]
    health=[("Fitness goal",assessment.goal.name),("Food preference",PREFERENCES[assessment.food_preference]),
        ("Egg preference","Eggs allowed" if assessment.eggs_allowed else "Eggs not allowed"),
        ("Diet preference",show(assessment.diet_preference)),("Training level",assessment.training_level),
        ("Activity level",assessment.activity_level),("Workout experience",show(assessment.experience)),
        ("Existing injuries",show(assessment.injuries)),("Food allergies",show(assessment.allergies)),
        ("Restrictions",show(assessment.restrictions)),("Food dislikes",show(assessment.dislikes)),
        ("Health limitations",show(assessment.health_limitations)),("Trainer instructions",show(assessment.trainer_instructions)),
        ("Trainer remarks",show(assessment.remarks))]
    return dict(title="Member Fitness Assessment",sections=[member_section(assessment.member,assessment.trainer.name),
        dict(title="Assessment & body measurements",rows=rows),
        dict(title="Fitness, diet & health information",rows=health),
        dict(title="Assessment photo",images=[dict(id=assessment.id,filename=assessment.photo,label="Assessment photo")]) if assessment.photo else dict(title="Signatures",notes=["Sign below after reviewing the recorded assessment."])])

def plan_document(assignment,kind):
    plan=assignment.snapshot[kind]
    sections=[member_section(assignment.member,assignment.snapshot["trainer_name"]),
        dict(title="Assigned plan",rows=[("Plan",plan["name"]),("Goal",plan["goal"]),
            ("Duration",str(assignment.duration)+" days"),("Start",assignment.start_date.isoformat()),
            ("End",assignment.end_date.isoformat()),("Trainer instructions",show(assignment.health_review))])]
    if assignment.override_reason:
        sections.append(dict(title="Recorded restriction override",notes=[assignment.override_reason]+assignment.snapshot.get("warnings",[])))
    if kind=="diet":
        sections.append(dict(title="Diet targets",rows=[("Food preference",PREFERENCES[plan["preference"]]),
            ("Egg preference","Eggs allowed" if plan["eggs_allowed"] else "Eggs not allowed"),
            ("Diet category",plan["category"]),("Water target",show(plan["water_target"]," litres")),
            *[(key.title()+" target",show(value," kcal" if key=="calories" else " g")) for key,value in plan["targets"].items()]],
            notes=[plan.get("description","")]))
        photo_keys = dict.fromkeys(
            (food["name"], food.get("photo_id"))
            for day in plan["days"] for meal in day["meals"] for food in meal["foods"]
        )
        photos = []
        for name, photo_id in photo_keys:
            path = food_photo_path(name, photo_id)
            if path and path.is_file():
                photos.append(dict(name=name, photo_id=photo_id, path=path))
        if photos:
            sections.append(dict(title="Food photos", food_photos=photos))
        for day in plan["days"]:
            rows=[]
            for meal in day["meals"]:
                for food in meal["foods"]:
                    rows.append([meal["time"]+" / "+meal["name"],food["name"],
                        f"{food['quantity']:g} {food['unit']}",f"{food['calories']:g}",
                        f"{food['protein']:g} / {food['carbs']:g} / {food['fat']:g}"])
            notes=([day["instructions"]] if day.get("instructions") else [])+[
                meal["name"]+": "+meal["instructions"] for meal in day["meals"] if meal["instructions"]]
            sections.append(dict(title=f"Day {day['day']} - diet schedule",
                headers=["Meal / time","Food","Quantity","kcal","P / C / F (g)"],table=rows,notes=notes))
    else:
        sections.append(dict(title="Training instructions",rows=[("Difficulty",plan["level"])],notes=[plan.get("description","")]))
        for day in plan["days"]:
            rows=[]
            notes=[day["instructions"]] if day.get("instructions") else []
            for item in day["exercises"]:
                rows.append([item["name"],f"{item['sets']} x {item['reps']}",f"{item['weight_kg']:g} kg",
                             f"{item['duration_minutes']:g} min",str(item["rest_seconds"])+" sec"])
                if item["instructions"]: notes.append(item["name"]+": "+item["instructions"])
                if item["safety_notes"]: notes.append("Safety - "+item["name"]+": "+item["safety_notes"])
            if day["rest"]: notes.append("Rest day. No exercises scheduled.")
            sections.append(dict(title=f"Day {day['day']} - "+(day["title"] or "Workout"),
                headers=["Exercise","Sets x reps","Weight","Duration","Rest"],table=rows,notes=notes))
    return dict(title=f"{assignment.duration}-Day "+("Diet" if kind=="diet" else "Workout")+" Plan",sections=sections)

def report_document(report,assignment):
    sections=[dict(title="Member information",rows=[("Member ID",str(report["member_id"])),
        ("Member",report["member"]),("Mobile",show(report["mobile"])),("Trainer",report["trainer"]),
        ("Report period",report["start"]+" to "+report["end"])]),
        dict(title="Starting & final assessment",headers=["Measurement","Starting","Final","Change"],
             table=[[row["label"],show(row["start"]),show(row["final"]),show(row["difference"])] for row in report["measurements"]]),
        dict(title="Recorded performance",rows=[
            ("Diet completion",show(report["diet_pct"],"%")),("Workout completion",show(report["workout_pct"],"%")),
            ("Attendance",show(report["attendance_pct"],"%")),
            ("Completed meals",str(report["meals_done"])+"/"+str(report["meals"])),
            ("Completed exercises",str(report["exercises_done"])+"/"+str(report["exercises"])),
            ("Gym attendance",str(report["attendance"])+"/"+str(report["elapsed_days"])+" elapsed days"),
            ("Trainer remarks",show(report["trainer_remarks"]))],
            notes=["Totals include elapsed scheduled activities only. Attendance uses elapsed calendar days.",
                   "Final measurements are shown only when a final assessment was actually recorded."]),
        dict(title="Daily progress",headers=["Date","Meals","Exercises","Water","Weight","Attendance"],
            table=[[row["date"],f"{row['meals_done']}/{row['meals']}",f"{row['exercises_done']}/{row['exercises']}",
                    str(row["water"])+" L",show(row["weight"]," kg"),"Present" if row["attended"] else "Not recorded"] for row in report["days"]])]
    images=[]
    for key,label in (("starting","Starting photo"),("final","Final photo")):
        assessment=report.get(key)
        if assessment and assessment.get("photo"):
            images.append(dict(id=assessment["id"],filename=assessment["photo"],label=label))
    if images: sections.append(dict(title="Assessment photos",images=images))
    return dict(title="Fitness Progress & Results",sections=sections)

def build_pdf(document):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle, Image, KeepTogether
    from reportlab.graphics.shapes import Drawing, Rect, Polygon
    buffer=BytesIO()
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name="FitnessBody",fontName="Helvetica",fontSize=9,leading=13,spaceAfter=5))
    styles.add(ParagraphStyle(name="FitnessTitle",fontName="Helvetica-Bold",fontSize=19,leading=24,textColor=colors.HexColor("#c44724"),spaceAfter=12))
    styles.add(ParagraphStyle(name="FitnessHeading",fontName="Helvetica-Bold",fontSize=12,leading=16,spaceBefore=12,spaceAfter=8,keepWithNext=True))
    def paragraph(value,style="FitnessBody"):
        safe=escape(str(value)).replace("\n","<br/>")
        return Paragraph(safe,styles[style])
    gym=get_settings()
    logo=Drawing(32,32)
    logo.add(Rect(0,0,32,32,rx=6,ry=6,fillColor=colors.HexColor("#ff683b"),strokeColor=None))
    logo.add(Polygon([19,28,8,14,15,14,12,3,25,19,18,19],fillColor=colors.HexColor("#101010"),strokeColor=None))
    brand=LongTable([[logo,paragraph(gym.gym_name,"FitnessTitle")]],colWidths=[15*mm,159*mm])
    brand.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"MIDDLE"),("LEFTPADDING",(0,0),(-1,-1),0)]))
    story=[brand,paragraph(gym.address or ""),
           paragraph(gym.phone or ""),paragraph(document["title"],"FitnessTitle")]
    for section in document["sections"]:
        section_start=len(story)
        story.append(paragraph(section["title"],"FitnessHeading"))
        for note in section.get("notes",[]):
            if note: story.append(paragraph(note))
        if section.get("rows"):
            data=[[paragraph(label),paragraph(value)] for label,value in section["rows"]]
            table=LongTable(data,colWidths=[52*mm,122*mm],hAlign="LEFT",splitInRow=1)
            table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("LINEBELOW",(0,0),(-1,-1),.3,colors.HexColor("#dddddd")),
                ("LEFTPADDING",(0,0),(-1,-1),6),("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),5)]))
            story.append(table)
        if section.get("headers"):
            headers=section["headers"]
            data=[[paragraph(value) for value in headers]]+[[paragraph(cell) for cell in row] for row in section.get("table",[])]
            widths=([48,38,32,19,37] if len(headers)==5 else [31,24,26,25,27,41] if len(headers)==6 else [55,39,40,40])
            table=LongTable(data,colWidths=[value*mm for value in widths],repeatRows=1,hAlign="LEFT",splitInRow=1)
            padding=2 if len(headers)==6 else 4
            table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),("BACKGROUND",(0,0),(-1,0),colors.HexColor("#eeeeee")),
                ("LINEBELOW",(0,0),(-1,-1),.3,colors.HexColor("#dddddd")),("TOPPADDING",(0,0),(-1,-1),padding),
                ("BOTTOMPADDING",(0,0),(-1,-1),padding),("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5)]))
            story.append(table)
        for image in section.get("images",[]):
            folder=current_app.config.get("FITNESS_UPLOAD_FOLDER",os.path.join(current_app.instance_path,"fitness_uploads"))
            path=os.path.join(folder,image["filename"])
            if os.path.isfile(path):
                from PIL import Image as PILImage
                with PILImage.open(path) as source: width,height=source.size
                scale=min(75*mm/width,65*mm/height)
                story.extend([paragraph(image["label"]),Image(path,width=width*scale,height=height*scale,hAlign="LEFT")])
        if section.get("food_photos"):
            gallery = []
            for photo in section["food_photos"]:
                picture = Image(str(photo["path"]), width=33*mm, height=21*mm,
                                kind="proportional", hAlign="LEFT")
                gallery.append([picture, Spacer(1, 2*mm), paragraph(photo["name"])])
            columns = 4
            gallery_rows = [gallery[i:i+columns] for i in range(0, len(gallery), columns)]
            gallery_rows[-1] += [""] * (columns-len(gallery_rows[-1]))
            table = LongTable(gallery_rows, colWidths=[43*mm]*columns, hAlign="LEFT")
            table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP"),
                                      ("BOTTOMPADDING",(0,0),(-1,-1),8)]))
            story.append(table)
        story.append(Spacer(1,4*mm))
        if section["title"].startswith("Day "):
            day_story=story[section_start:]
            del story[section_start:]
            story.append(KeepTogether(day_story))
    signatures=[Spacer(1,3*mm),paragraph("Member signature: ____________________"),
        paragraph("Trainer signature: ____________________"),
        paragraph("Based on recorded assessments and schedules. Results vary; no particular fitness result is guaranteed.")]
    if document["sections"][-1]["title"].startswith("Day "):
        story[-1]=KeepTogether(day_story+signatures)
    else:
        story.append(KeepTogether(signatures))
    def page_footer(canvas,doc):
        canvas.setFont("Helvetica",8);canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(18*mm,12*mm,"FitZone - Diet & Fitness Management")
        canvas.drawRightString(192*mm,12*mm,f"Page {doc.page}")
    SimpleDocTemplate(buffer,pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,
        topMargin=18*mm,bottomMargin=22*mm,title=document["title"],author=gym.gym_name).build(
            story,onFirstPage=page_footer,onLaterPages=page_footer)
    buffer.seek(0)
    return buffer
