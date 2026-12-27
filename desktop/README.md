# AutoDropCgm Desktop v1.0

Windows / Linux / VPS အတွက် AutoDropCgm desktop version. Android app နဲ့
member system အတူတူပဲ — member တစ်ယောက် device ၂ လုံး (ဖုန်း + desktop/VPS)။

## Windows
`AutoDropCgm.exe` ကို double-click ဖွင့်ပါ။ Python/Node script run ဖို့
python.org နဲ့ nodejs.org ကနေ install လုပ်ထားပါ (Python: "Add to PATH" tick)။

## Linux (GUI)
```bash
chmod +x AutoDropCgm-linux
./AutoDropCgm-linux
```

## VPS (display မရှိ — CLI)
```bash
chmod +x AutoDropCgm-linux
./AutoDropCgm-linux --cli username your_telegram_username
./AutoDropCgm-linux --cli verify     # SR code ကို @AirdropScriptPrivate_bot ဆီ ပို့ပါ
./AutoDropCgm-linux --cli store
./AutoDropCgm-linux --cli download kin-id-mining
./AutoDropCgm-linux --cli list
./AutoDropCgm-linux --cli run kin-id-mining
```
VPS မှာ python3 + nodejs လိုပါတယ်: `sudo apt install python3 nodejs`
Background run: `nohup ./AutoDropCgm-linux --cli run <id> > run.log 2>&1 &`
(သို့မဟုတ် tmux/screen သုံးပါ။)

## Source ကနေ run
```bash
pip install cryptography
python3 autodropcgm.py          # GUI
python3 autodropcgm.py --cli --help
```
Data: `~/.autodropcgm/` (config + scripts). Data file တွေ update မှာ မပျောက်ပါ။
