import os
import time
import json
import threading
import requests
import asyncio
from datetime import datetime
from dotenv import load_dotenv
import MetaTrader5 as mt5
from telethon import TelegramClient, events

# ===== COLOR =====
from colorama import init, Fore, Style
init(autoreset=True)

load_dotenv()

try:
    asyncio.get_running_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

# ================= CONFIG =================

class Config:
    MT5_LOGIN=int(os.getenv("MT5_LOGIN",0))
    MT5_PASSWORD=os.getenv("MT5_PASSWORD","")
    MT5_SERVER=os.getenv("MT5_SERVER","")

    LOT=float(os.getenv("DEFAULT_LOT_SIZE",0.01))
    MIN_SCORE=float(os.getenv("MIN_SENTIMENT_SCORE",0.6))

    API_KEY=os.getenv("OPENROUTER_API_KEY","")
    MODEL=os.getenv("OPENROUTER_MODEL","openai/gpt-4o-mini")

    TG_API_ID=int(os.getenv("TG_API_ID",0))
    TG_API_HASH=os.getenv("TG_API_HASH","")

    raw=os.getenv("TG_CHANNELS","")
    TG_CHANNELS=[c.strip() for c in raw.split(",") if c.strip()]

    ENTRY_OFFSET=0.5
    TP_DISTANCE=2
    SL_DISTANCE=5

print(Fore.CYAN+"📡 Channels:",Config.TG_CHANNELS)

# ================= AI =================

class AI:
    def analyze(self,text):

        prompt=f"""
Analyze forex news and return ONLY JSON:

{text}

{{"direction":"BUY/SELL/NONE","confidence":0-100}}
"""

        try:
            r=requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization":f"Bearer {Config.API_KEY}",
                    "Content-Type":"application/json"
                },
                json={
                    "model":Config.MODEL,
                    "messages":[{"role":"user","content":prompt}],
                    "temperature":0.2
                },
                timeout=30
            )

            data=r.json()
            content=data["choices"][0]["message"]["content"]

            content=content.replace("```json","").replace("```","")

            start=content.find("{")
            end=content.rfind("}")+1

            result=json.loads(content[start:end])

            if result["confidence"]/100 < Config.MIN_SCORE:
                return None

            print(Fore.MAGENTA+"🧠 AI:",result)

            return result["direction"]

        except:
            return None

# ================= TRADER =================

class Trader:

    def connect(self):
        mt5.initialize()
        mt5.login(
            Config.MT5_LOGIN,
            password=Config.MT5_PASSWORD,
            server=Config.MT5_SERVER
        )
        print(Fore.GREEN+"✅ MT5 Connected")

    def open_trade(self,dir):

        symbol="XAUUSDc"
        tick=mt5.symbol_info_tick(symbol)

        if not tick:
            return

        price=tick.ask if dir=="BUY" else tick.bid

        if dir=="BUY":
            entry=price-Config.ENTRY_OFFSET
            tp=entry+Config.TP_DISTANCE
            sl=entry-Config.SL_DISTANCE
            t=mt5.ORDER_TYPE_BUY_LIMIT
        else:
            entry=price+Config.ENTRY_OFFSET
            tp=entry-Config.TP_DISTANCE
            sl=entry+Config.SL_DISTANCE
            t=mt5.ORDER_TYPE_SELL_LIMIT

        result=mt5.order_send({
            "action":mt5.TRADE_ACTION_PENDING,
            "symbol":symbol,
            "volume":Config.LOT,
            "type":t,
            "price":entry,
            "tp":tp,
            "sl":sl,
            "deviation":20,
            "magic":999,
            "comment":"AI LIMIT",
            "type_time":mt5.ORDER_TIME_GTC
        })

        if result.retcode==mt5.TRADE_RETCODE_DONE:
            print(Fore.YELLOW+f"📌 LIMIT {dir} @ {entry}")

            threading.Thread(
                target=self.cancel_after_30s,
                args=(result.order,),
                daemon=True
            ).start()

    def cancel_after_30s(self,ticket):
        time.sleep(30)
        orders=mt5.orders_get(ticket=ticket)
        if orders:
            mt5.order_send({
                "action":mt5.TRADE_ACTION_REMOVE,
                "order":ticket
            })
            print(Fore.RED+"⌛ Order canceled")

# ================= DASHBOARD =================

class Dashboard:

    def run(self):

        last_positions=-1
        last_profit=None

        while True:
            acc=mt5.account_info()
            pos=mt5.positions_get()

            if not acc:
                time.sleep(2)
                continue

            count=len(pos) if pos else 0
            profit=round(acc.profit,2)

            if count!=last_positions or profit!=last_profit:

                os.system("cls" if os.name=="nt" else "clear")

                profit_color=Fore.GREEN if acc.profit>=0 else Fore.RED

                print(Fore.CYAN+"═══════════════════════════════")
                print(Fore.CYAN+"      📊 AI GOLD BOT")
                print(Fore.CYAN+"═══════════════════════════════\n")

                print(Fore.YELLOW+"💰 ACCOUNT")
                print(Fore.WHITE+f"Balance : ${acc.balance:.2f}")
                print(Fore.WHITE+f"Equity  : ${acc.equity:.2f}")
                print(profit_color+f"Profit  : ${acc.profit:.2f}\n")

                print(Fore.YELLOW+"📈 TRADES")
                print(Fore.WHITE+f"Open Positions : {count}\n")

                print(Fore.YELLOW+"⚡ STATUS")
                print(Fore.GREEN+"Bot  : ACTIVE")
                print(Fore.WHITE+"Time :",datetime.now().strftime("%H:%M:%S"))

                print(Fore.CYAN+"\n═══════════════════════════════")

                last_positions=count
                last_profit=profit

            time.sleep(2)

# ================= TELEGRAM =================

class TelegramNews:

    def __init__(self,callback):
        self.callback=callback
        self.client=TelegramClient(
            "session",
            Config.TG_API_ID,
            Config.TG_API_HASH
        )

    async def start(self):
        await self.client.start()
        print(Fore.GREEN+"✅ Telegram Connected")

        @self.client.on(events.NewMessage(chats=Config.TG_CHANNELS))
        async def handler(event):

            text=event.message.text

            if not text:
                return

            if text.strip().startswith("http"):
                return

            print(Fore.BLUE+"\n📰 NEWS:",text[:120])
            self.callback(text)

        print(Fore.CYAN+"📡 Listening:",Config.TG_CHANNELS)
        await self.client.run_until_disconnected()

# ================= BOT =================

class Bot:

    def __init__(self):
        self.ai=AI()
        self.trader=Trader()

    def on_news(self,text):
        d=self.ai.analyze(text)
        if d:
            self.trader.open_trade(d)

    def run(self):

        self.trader.connect()

        threading.Thread(
            target=Dashboard().run,
            daemon=True
        ).start()

        tg=TelegramNews(self.on_news)

        asyncio.get_event_loop().run_until_complete(
            tg.start()
        )

# ================= ENTRY =================

if __name__=="__main__":
    Bot().run()
