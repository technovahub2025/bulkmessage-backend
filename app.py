import os
import time
import csv
import json
import requests
from flask import Flask, request, render_template, send_file, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from werkzeug.utils import secure_filename

load_dotenv()
PORT = int(os.getenv("PORT", 8000)) 

ACCESS_TOKEN = os.getenv("ACCESS_TOKEN")
PHONE_NUMBER_ID = os.getenv("PHONE_NUMBER_ID")

app = Flask(__name__)
CORS(app)

# Configuration
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
ALLOWED_EXTENSIONS = {'csv'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS 

WHATSAPP_API_URL = f"https://graph.facebook.com/v20.0/{PHONE_NUMBER_ID}/messages"
TEMPLATES_FILE = "local_templates.json"

def load_templates():
    if os.path.exists(TEMPLATES_FILE):
        with open(TEMPLATES_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_templates(templates):
    with open(TEMPLATES_FILE, 'w') as f:
        json.dump(templates, f, indent=2)

def send_template_message(phone, template_name, language, variables):
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    components = []
    if variables:
        components.append({
            "type": "body",
            "parameters": [{"type": "text", "text": str(v)} for v in variables]
        })

    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language},
            "components": components
        }
    }
    r = requests.post(WHATSAPP_API_URL, headers=headers, json=payload)
    return r.json()

def send_text_message(phone, message, variables=None):
    headers = {
        "Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json"
    }
    
    # Replace placeholders in message with variables
    if variables:
        for i, var in enumerate(variables, 1):
            placeholder = f"{{var{i}}}"
            message = message.replace(placeholder, str(var))
    
    payload = {
        "messaging_product": "whatsapp",
        "to": phone,
        "type": "text",
        "text": {
            "body": message
        }
    }
    r = requests.post(WHATSAPP_API_URL, headers=headers, json=payload)
    return r.json()

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        message_type = request.form.get("message_type", "template")
        csv_file = request.files["csv_file"]

        # Handle CSV with or without headers
        csv_content = csv_file.stream.read().decode("utf-8").splitlines()
        
        # Check if CSV has headers by looking at first row
        first_row = csv_content[0].strip()
        has_headers = any(char.isalpha() for char in first_row) and not first_row.replace('+', '').replace('-', '').replace(' ', '').isdigit()
        
        results = []
        
        if message_type == "template":
            template_name = request.form["template_name"]
            language = request.form["language"]
            
            if has_headers:
                reader = csv.DictReader(csv_content)
                for row in reader:
                    phone = row["phone"]
                    variables = [row[col] for col in row if col.startswith("var")]
                    res = send_template_message(phone, template_name, language, variables)
                    results.append({"phone": phone, "response": res})
                    time.sleep(1)  # avoid rate limits
            else:
                # CSV with only phone numbers, no headers
                reader = csv.reader(csv_content)
                for row in reader:
                    if row and row[0].strip():  # Skip empty rows
                        phone = row[0].strip()
                        res = send_template_message(phone, template_name, language, [])
                        results.append({"phone": phone, "response": res})
                        time.sleep(1)  # avoid rate limits
        
        elif message_type == "text":
            custom_message = request.form["custom_message"]
            
            if has_headers:
                reader = csv.DictReader(csv_content)
                for row in reader:
                    phone = row["phone"]
                    variables = [row[col] for col in row if col.startswith("var")]
                    res = send_text_message(phone, custom_message, variables)
                    results.append({"phone": phone, "response": res})
                    time.sleep(1)  # avoid rate limits
            else:
                # CSV with only phone numbers, no headers
                reader = csv.reader(csv_content)
                for row in reader:
                    if row and row[0].strip():  # Skip empty rows
                        phone = row[0].strip()
                        res = send_text_message(phone, custom_message, [])
                        results.append({"phone": phone, "response": res})
                        time.sleep(1)  # avoid rate limits

        with open("results.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["phone", "response"])
            writer.writeheader()
            for r in results:
                writer.writerow(r)

        return send_file("results.csv", as_attachment=True)

    templates = load_templates()
    return render_template("index.html", templates=templates)

@app.route("/api/templates", methods=["GET"])
def api_get_templates():
    try:
        templates = load_templates()
        return jsonify({
            "success": True,
            "templates": templates
        })
    except Exception as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

@app.route("/api/upload-csv", methods=["POST"])
def api_upload_csv():
    try:
        if 'csv_file' not in request.files:
            return jsonify({
                "success": False,
                "message": "No file provided"
            }), 400
        
        file = request.files['csv_file']
        if file.filename == '':
            return jsonify({
                "success": False,
                "message": "No file selected"
            }), 400
        
        if not allowed_file(file.filename):
            return jsonify({
                "success": False,
                "message": "Invalid file type. Only CSV files are allowed"
            }), 400
        
        # Process CSV
        csv_content = file.stream.read().decode("utf-8").splitlines()
        
        # Check if CSV has headers
        first_row = csv_content[0].strip()
        has_headers = any(char.isalpha() for char in first_row) and not first_row.replace('+', '').replace('-', '').replace(' ', '').isdigit()
        
        recipients = []
        
        if has_headers:
            reader = csv.DictReader(csv_content)
            for row in reader:
                if 'phone' in row and row['phone'].strip():
                    recipients.append({
                        'phone': row['phone'].strip(),
                        'variables': [row[col] for col in row if col.startswith("var")]
                    })
        else:
            reader = csv.reader(csv_content)
            for row in reader:
                if row and row[0].strip():
                    recipients.append({
                        'phone': row[0].strip(),
                        'variables': []
                    })
        
        return jsonify({
            "success": True,
            "recipients": recipients,
            "total_count": len(recipients)
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error processing CSV: {str(e)}"
        }), 500

@app.route("/api/send-bulk", methods=["POST"])
def api_send_bulk():
    try:
        data = request.get_json()
        
        if not data:
            return jsonify({
                "success": False,
                "message": "No data provided"
            }), 400
        
        message_type = data.get('message_type')
        recipients = data.get('recipients', [])
        
        if not recipients:
            return jsonify({
                "success": False,
                "message": "No recipients provided"
            }), 400
        
        results = []
        successful = 0
        
        for recipient in recipients:
            phone = recipient['phone']
            variables = recipient.get('variables', [])
            
            if message_type == "template":
                template_name = data.get('template_name')
                language = data.get('language', 'en_US')
                
                if not template_name:
                    results.append({
                        "phone": phone,
                        "success": False,
                        "error": "Template name required"
                    })
                    continue
                
                res = send_template_message(phone, template_name, language, variables)
                
            elif message_type == "text":
                custom_message = data.get('custom_message')
                
                if not custom_message:
                    results.append({
                        "phone": phone,
                        "success": False,
                        "error": "Custom message required"
                    })
                    continue
                
                res = send_text_message(phone, custom_message, variables)
            else:
                results.append({
                    "phone": phone,
                    "success": False,
                    "error": "Invalid message type"
                })
                continue
            
            success = res.get('messages') is not None
            if success:
                successful += 1
            
            results.append({
                "phone": phone,
                "success": success,
                "response": res
            })
            
            # Rate limiting
            time.sleep(1)
        
        return jsonify({
            "success": True,
            "total_sent": len(results),
            "successful": successful,
            "failed": len(results) - successful,
            "results": results
        })
        
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error sending bulk messages: {str(e)}"
        }), 500

@app.route("/get_template", methods=["GET"])
def get_template():
    template_name = request.args.get("name")
    templates = load_templates()
    
    if template_name in templates:
        return jsonify({"success": True, "message": templates[template_name]})
    else:
        return jsonify({"success": False, "message": "Template not found!"})

@app.route("/save_template", methods=["POST"])
def save_template():
    template_name = request.form["template_name"]
    template_message = request.form["template_message"]
    
    templates = load_templates()
    templates[template_name] = template_message
    save_templates(templates)
    
    return jsonify({"success": True, "message": "Template saved successfully!"})

@app.route("/delete_template", methods=["POST"])
def delete_template():
    template_name = request.form["template_name"]
    
    templates = load_templates()
    if template_name in templates:
        del templates[template_name]
        save_templates(templates)
        return jsonify({"success": True, "message": "Template deleted successfully!"})
    else:
        return jsonify({"success": False, "message": "Template not found!"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT)

