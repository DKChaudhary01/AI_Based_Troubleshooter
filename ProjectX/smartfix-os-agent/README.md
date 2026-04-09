# SmartFix OS Agent

## Run app

```powershell
python main.py
```

## Optional ChatGPT API recommendations

```powershell
$env:OPENAI_API_KEY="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"
```

Without API key, app still works with local dataset + learned KB.

## Build .exe later

```powershell
python -m pip install -r requirements.txt
pyinstaller --onefile --windowed --name SmartFixOSAgent main.py
```

Output will be in `dist\\SmartFixOSAgent.exe`.
