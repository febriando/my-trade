//+------------------------------------------------------------------+
//|                                            TradingBridgeEA.mq5   |
//|                    Production Execution Bridge for MetaTrader 5   |
//|                             Connected to FastAPI Logic Layer     |
//+------------------------------------------------------------------+
#property copyright   "MT5 Automated Trading System"
#property link        "https://github.com/my-trade"
#property version     "1.00"
#property strict

#include <Trade\Trade.mqh>
#include <Trade\PositionInfo.mqh>
#include <Trade\AccountInfo.mqh>

//--- EA Inputs
input group "=== Backend Connection Settings ==="
input string   InpBackendUrl         = "http://127.0.0.1:8000/api/v1/bridge"; // Bridge Base URL
input string   InpApiKey             = "mt5-bridge-secret-token-key-2026";    // Secret API Key
input int      InpHeartbeatSeconds   = 5;                                     // Heartbeat Interval (sec)
input int      InpPollOrdersSeconds  = 2;                                     // Order Poll Interval (sec)
input int      InpAnalyzeIntervalSeconds = 15;                                // Market Strategy Analysis Interval (sec)
input ulong    InpMagicNumber        = 202601;                                // EA Magic Number

input group "=== Strategy Execution Settings ==="
input ENUM_TIMEFRAMES InpStrategyTimeframe = PERIOD_M15;                      // Strategy Analysis Timeframe
input int      InpBarsToAnalyze      = 100;                                   // Historical Bars for Technical Warmup

input ulong    InpMaxSlippage        = 20;                                    // Deviation / Slippage (pts)
input bool     InpVerboseLogs        = true;                                  // Verbose Diagnostic Logs

//--- Global Objects
CTrade         m_trade;
CPositionInfo  m_position;
CAccountInfo   m_account;

ulong          g_last_heartbeat_ms = 0;
ulong          g_last_order_poll_ms = 0;
ulong          g_last_position_sync_ms = 0;
ulong          g_last_market_analysis_ms = 0;


// Circular buffer for local duplicate prevention
string         g_processed_requests[100];
int            g_processed_head = 0;

//+------------------------------------------------------------------+
//| Check if request was already processed locally                   |
//+------------------------------------------------------------------+
bool IsRequestProcessed(const string req_id)
{
   if(StringLen(req_id) == 0) return true;
   for(int i = 0; i < 100; i++)
   {
      if(g_processed_requests[i] == req_id) return true;
   }
   return false;
}

void MarkRequestProcessed(const string req_id)
{
   g_processed_requests[g_processed_head] = req_id;
   g_processed_head = (g_processed_head + 1) % 100;
}

//+------------------------------------------------------------------+
//| Helper: Send HTTP WebRequest                                     |
//+------------------------------------------------------------------+
int SendHttpRequest(const string method, const string url, const string json_body, string &response_text)
{
   char post_data[];
   char result_data[];
   string result_headers;
   string headers = "Content-Type: application/json\r\n" +
                    "X-Bridge-Key: " + InpApiKey + "\r\n";

   int data_len = 0;
   if(method == "POST" && StringLen(json_body) > 0)
   {
      data_len = StringToCharArray(json_body, post_data, 0, WHOLE_ARRAY, CP_UTF8) - 1;
      ArrayResize(post_data, data_len);
   }

   ResetLastError();
   int res = WebRequest(method, url, headers, 3000, post_data, result_data, result_headers);
   if(res == -1)
   {
      int err = GetLastError();
      if(err == 4014)
      {
         PrintFormat("[ERROR] WebRequest not allowed! Add URL '%s' in Tools -> Options -> Expert Advisors.", url);
      }
      else
      {
         PrintFormat("[ERROR] WebRequest failed to '%s' with error code: %d", url, err);
      }
      return -1;
   }

   response_text = CharArrayToString(result_data, 0, WHOLE_ARRAY, CP_UTF8);
   return res;

}

//+------------------------------------------------------------------+
//| Retcode Description Formatter                                    |
//+------------------------------------------------------------------+
string GetRetcodeDescription(const uint retcode)
{
   switch(retcode)
   {
      case TRADE_RETCODE_DONE:           return "TRADE_RETCODE_DONE";
      case TRADE_RETCODE_PLACED:         return "TRADE_RETCODE_PLACED";
      case TRADE_RETCODE_REQUOTE:        return "TRADE_RETCODE_REQUOTE";
      case TRADE_RETCODE_REJECT:         return "TRADE_RETCODE_REJECT";
      case TRADE_RETCODE_CANCEL:         return "TRADE_RETCODE_CANCEL";
      case TRADE_RETCODE_INVALID_VOLUME: return "TRADE_RETCODE_INVALID_VOLUME";
      case TRADE_RETCODE_INVALID_PRICE:  return "TRADE_RETCODE_INVALID_PRICE";
      case TRADE_RETCODE_INVALID_STOPS:  return "TRADE_RETCODE_INVALID_STOPS";
      case TRADE_RETCODE_TRADE_DISABLED: return "TRADE_RETCODE_TRADE_DISABLED";
      case TRADE_RETCODE_MARKET_CLOSED:  return "TRADE_RETCODE_MARKET_CLOSED";
      case TRADE_RETCODE_NO_MONEY:       return "TRADE_RETCODE_NO_MONEY";
      case TRADE_RETCODE_PRICE_CHANGED:  return "TRADE_RETCODE_PRICE_CHANGED";
      case TRADE_RETCODE_TOO_MANY_REQUESTS: return "TRADE_RETCODE_TOO_MANY_REQUESTS";
      default: return StringFormat("RETCODE_%u", retcode);
   }
}

//+------------------------------------------------------------------+
//| Transmit Heartbeat to Backend                                    |
//+------------------------------------------------------------------+
void SendHeartbeat()
{
   string account_id = IntegerToString(m_account.Login());
   string broker     = m_account.Company();
   string server     = m_account.Server();
   string currency   = m_account.Currency();
   int    leverage   = (int)m_account.Leverage();
   double balance    = m_account.Balance();
   double equity     = m_account.Equity();
   double margin     = m_account.Margin();
   double free_margin= m_account.FreeMargin();
   double profit     = m_account.Profit();

   int open_positions_count = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      if(m_position.SelectByIndex(i))
      {
         if(m_position.Magic() == InpMagicNumber || InpMagicNumber == 0)
            open_positions_count++;
      }
   }

   string payload = StringFormat(
      "{\"request_id\":\"hb-%d\",\"timestamp\":\"%s\",\"ea_version\":\"1.0.0\",\"account_id\":\"%s\",\"broker\":\"%s\",\"server\":\"%s\",\"currency\":\"%s\",\"leverage\":%d,\"balance\":%.2f,\"equity\":%.2f,\"margin\":%.2f,\"free_margin\":%.2f,\"floating_profit\":%.2f,\"open_positions_count\":%d}",
      (int)TimeLocal(),
      TimeToString(TimeLocal(), TIME_DATE|TIME_SECONDS),
      account_id, broker, server, currency, leverage, balance, equity, margin, free_margin, profit, open_positions_count
   );

   string response = "";
   int code = SendHttpRequest("POST", InpBackendUrl + "/heartbeat", payload, response);
   if(code == 200)
   {
      if(InpVerboseLogs)
         PrintFormat("[HEARTBEAT] OK: Balance=%.2f, Equity=%.2f, OpenPos=%d", balance, equity, open_positions_count);
   }
   else
   {
      PrintFormat("[HEARTBEAT] Response code: %d | Response: %s", code, response);
   }
}

//+------------------------------------------------------------------+
//| Synchronize Active Positions with Backend                        |
//+------------------------------------------------------------------+
void SyncPositions()
{
   string account_id = IntegerToString(m_account.Login());
   string positions_json = "[";
   bool first = true;

   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      if(!m_position.SelectByIndex(i)) continue;
      if(InpMagicNumber != 0 && m_position.Magic() != InpMagicNumber) continue;

      if(!first) positions_json += ",";
      first = false;

      string side = (m_position.PositionType() == POSITION_TYPE_BUY) ? "BUY" : "SELL";
      positions_json += StringFormat(
         "{\"ticket\":%I64u,\"symbol\":\"%s\",\"side\":\"%s\",\"volume\":%.2f,\"open_price\":%.5f,\"current_price\":%.5f,\"stop_loss\":%.5f,\"take_profit\":%.5f,\"profit\":%.2f,\"magic_number\":%d}",
         m_position.Ticket(),
         m_position.Symbol(),
         side,
         m_position.Volume(),
         m_position.PriceOpen(),
         m_position.PriceCurrent(),
         m_position.StopLoss(),
         m_position.TakeProfit(),
         m_position.Profit(),
         (int)m_position.Magic()
      );
   }
   positions_json += "]";

   string payload = StringFormat(
      "{\"request_id\":\"sync-%d\",\"timestamp\":\"%s\",\"account_id\":\"%s\",\"positions\":%s}",
      (int)TimeLocal(),
      TimeToString(TimeLocal(), TIME_DATE|TIME_SECONDS),
      account_id,
      positions_json
   );

   string response = "";
   SendHttpRequest("POST", InpBackendUrl + "/positions/sync", payload, response);
}

//+------------------------------------------------------------------+
//| Report Order Execution Callback to Backend                       |
//+------------------------------------------------------------------+
void SendExecutionCallback(
   const string req_id,
   const string idemp_key,
   const string status_val,
   const uint retcode,
   const ulong ticket,
   const string symbol,
   const string side,
   const double volume,
   const double price,
   const double sl,
   const double tp,
   const string err_msg
)
{
   string account_id = IntegerToString(m_account.Login());
   string payload = StringFormat(
      "{\"request_id\":\"%s\",\"idempotency_key\":\"%s\",\"account_id\":\"%s\",\"status\":\"%s\",\"retcode\":%u,\"retcode_description\":\"%s\",\"ticket\":%I64u,\"symbol\":\"%s\",\"side\":\"%s\",\"volume\":%.2f,\"price\":%.5f,\"stop_loss\":%.5f,\"take_profit\":%.5f,\"error_message\":\"%s\"}",
      req_id, idemp_key, account_id, status_val, retcode, GetRetcodeDescription(retcode),
      ticket, symbol, side, volume, price, sl, tp, err_msg
   );

   string response = "";
   SendHttpRequest("POST", InpBackendUrl + "/orders/execution-result", payload, response);
}

//+------------------------------------------------------------------+
//| Simple JSON Field Extractor                                      |
//+------------------------------------------------------------------+
string ExtractJsonString(const string json, const string field_name)
{
   string key = "\"" + field_name + "\":\"";
   int start = StringFind(json, key);
   if(start == -1) return "";
   start += StringLen(key);
   int end = StringFind(json, "\"", start);
   if(end == -1) return "";
   return StringSubstr(json, start, end - start);
}

double ExtractJsonDouble(const string json, const string field_name)
{
   string key = "\"" + field_name + "\":";
   int start = StringFind(json, key);
   if(start == -1) return 0.0;
   start += StringLen(key);
   int end = StringFind(json, ",", start);
   if(end == -1) end = StringFind(json, "}", start);
   if(end == -1) return 0.0;
   return StringToDouble(StringSubstr(json, start, end - start));
}

//+------------------------------------------------------------------+
//| Execute Received Order Command                                   |
//+------------------------------------------------------------------+
void ExecuteOrderCommand(const string order_json)
{
   string req_id    = ExtractJsonString(order_json, "request_id");
   string idemp_key = ExtractJsonString(order_json, "idempotency_key");
   string command   = ExtractJsonString(order_json, "command");
   string symbol    = ExtractJsonString(order_json, "symbol");
   string side      = ExtractJsonString(order_json, "side");
   double volume    = ExtractJsonDouble(order_json, "volume");
   double sl        = ExtractJsonDouble(order_json, "stop_loss");
   double tp        = ExtractJsonDouble(order_json, "take_profit");
   string comment   = ExtractJsonString(order_json, "comment");

   if(IsRequestProcessed(req_id))
   {
      PrintFormat("[GUARD] Duplicate request skipped: %s (Key: %s)", req_id, idemp_key);
      return;
   }

   ulong ticket_to_close = (ulong)ExtractJsonDouble(order_json, "ticket");

   if(command == "POSITION_CLOSE" || side == "CLOSE")
   {
      PrintFormat("[DISPATCH] Received POSITION_CLOSE command for ticket %I64u on %s", ticket_to_close, symbol);
      bool closed = false;
      if(ticket_to_close > 0)
         closed = m_trade.PositionClose(ticket_to_close);
      else
         closed = m_trade.PositionClose(symbol);

      uint retcode = m_trade.ResultRetcode();
      MarkRequestProcessed(req_id);

      if(closed && (retcode == TRADE_RETCODE_DONE || retcode == TRADE_RETCODE_PLACED))
      {
         PrintFormat("[CLOSED] Position %I64u closed successfully!", ticket_to_close);
         SendExecutionCallback(req_id, idemp_key, "CLOSED", retcode, ticket_to_close, symbol, "CLOSE", volume, 0.0, 0.0, 0.0, "");
      }
      else
      {
         string err = StringFormat("Position close failed: [%u] %s", retcode, GetRetcodeDescription(retcode));
         PrintFormat("[REJECTED] %s", err);
         SendExecutionCallback(req_id, idemp_key, "REJECTED", retcode, ticket_to_close, symbol, "CLOSE", volume, 0.0, 0.0, 0.0, err);
      }
      return;
   }

   if(command == "POSITION_MODIFY")
   {
      ulong ticket_to_mod = (ulong)ExtractJsonDouble(order_json, "ticket");
      PrintFormat("[DISPATCH] Modifying position ticket %I64u on %s (New SL: %.5f, New TP: %.5f)", ticket_to_mod, symbol, sl, tp);
      bool modded = m_trade.PositionModify(ticket_to_mod, sl, tp);
      uint retcode = m_trade.ResultRetcode();
      MarkRequestProcessed(req_id);

      if(modded && (retcode == TRADE_RETCODE_DONE || retcode == TRADE_RETCODE_PLACED))
      {
         PrintFormat("[MODIFIED] Position %I64u modified successfully! SL: %.5f, TP: %.5f", ticket_to_mod, sl, tp);
         SendExecutionCallback(req_id, idemp_key, "MODIFIED", retcode, ticket_to_mod, symbol, side, volume, 0.0, sl, tp, "");
      }
      else
      {
         string err = StringFormat("Position modify failed: [%u] %s", retcode, GetRetcodeDescription(retcode));
         PrintFormat("[REJECTED] %s", err);
         SendExecutionCallback(req_id, idemp_key, "REJECTED", retcode, ticket_to_mod, symbol, side, volume, 0.0, sl, tp, err);
      }
      return;
   }

   PrintFormat("[DISPATCH] Received %s %s %.2f lots on %s (SL: %.5f, TP: %.5f)", side, command, volume, symbol, sl, tp);

   m_trade.SetExpertMagicNumber(InpMagicNumber);
   m_trade.SetDeviationInPoints(InpMaxSlippage);

   bool success = false;
   if(side == "BUY")
   {
      double ask = SymbolInfoDouble(symbol, SYMBOL_ASK);
      success = m_trade.Buy(volume, symbol, ask, sl, tp, comment);
   }
   else if(side == "SELL")
   {
      double bid = SymbolInfoDouble(symbol, SYMBOL_BID);
      success = m_trade.Sell(volume, symbol, bid, sl, tp, comment);
   }

   uint retcode = m_trade.ResultRetcode();
   ulong ticket = m_trade.ResultOrder();
   double price = m_trade.ResultPrice();

   MarkRequestProcessed(req_id);

   if(success && (retcode == TRADE_RETCODE_DONE || retcode == TRADE_RETCODE_PLACED))
   {
      PrintFormat("[FILLED] Order filled successfully! Ticket: %I64u, Price: %.5f", ticket, price);
      SendExecutionCallback(req_id, idemp_key, "FILLED", retcode, ticket, symbol, side, volume, price, sl, tp, "");
   }
   else
   {
      string err = StringFormat("Trade failed: [%u] %s", retcode, GetRetcodeDescription(retcode));
      PrintFormat("[REJECTED] %s", err);
      SendExecutionCallback(req_id, idemp_key, "REJECTED", retcode, 0, symbol, side, volume, 0.0, sl, tp, err);
   }
}

//+------------------------------------------------------------------+
//| Poll Backend for Pending Orders                                  |
//+------------------------------------------------------------------+
void PollPendingOrders()
{
   string account_id = IntegerToString(m_account.Login());
   string url = InpBackendUrl + "/orders/pending?account_id=" + account_id;
   string response = "";

   int code = SendHttpRequest("GET", url, "", response);
   if(code != 200) return;

   // Parse orders array
   int start = StringFind(response, "\"orders\":[");
   if(start == -1) return;
   start += StringLen("\"orders\":[");
   int end = StringFind(response, "]", start);
   if(end == -1 || end <= start) return;

   string orders_array = StringSubstr(response, start, end - start);
   if(StringLen(orders_array) < 10) return; // Empty array

   // Split orders if multiple
   int obj_start = StringFind(orders_array, "{");
   while(obj_start != -1)
   {
      int obj_end = StringFind(orders_array, "}", obj_start);
      if(obj_end == -1) break;

      string single_order = StringSubstr(orders_array, obj_start, obj_end - obj_start + 1);
      ExecuteOrderCommand(single_order);

      obj_start = StringFind(orders_array, "{", obj_end + 1);
   }
}

//+------------------------------------------------------------------+
//| Send Recent Chart Bars to Backend for Automated Strategy Analysis|
//+------------------------------------------------------------------+
void SendMarketDataAnalysis()
{
   ENUM_TIMEFRAMES tf = (InpStrategyTimeframe == PERIOD_CURRENT) ? _Period : InpStrategyTimeframe;
   MqlRates rates[];
   ArraySetAsSeries(rates, true);
   int copied = CopyRates(_Symbol, tf, 0, InpBarsToAnalyze, rates);
   if(copied < 35) return;

   string symbol = _Symbol;
   string account_id = IntegerToString(m_account.Login());
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double tick_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   double tick_value = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_VALUE);
   double contract_size = SymbolInfoDouble(symbol, SYMBOL_TRADE_CONTRACT_SIZE);
   double min_lot = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   double max_lot = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX);
   double lot_step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   double spread = (double)SymbolInfoInteger(symbol, SYMBOL_SPREAD);

   string bars_json = "[";
   // Format chronologically from oldest to newest
   for(int i = copied - 1; i >= 0; i--)
   {
      bars_json += StringFormat(
         "{\"time\":%d,\"open\":%.5f,\"high\":%.5f,\"low\":%.5f,\"close\":%.5f,\"volume\":%d}",
         (int)rates[i].time, rates[i].open, rates[i].high, rates[i].low, rates[i].close, rates[i].tick_volume
      );
      if(i > 0) bars_json += ",";
   }
   bars_json += "]";

   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"timeframe\":\"%s\",\"account_id\":\"%s\",\"spread_points\":%.1f,\"point\":%.5f,\"digits\":%d,\"tick_size\":%.5f,\"tick_value\":%.5f,\"contract_size\":%.2f,\"min_lot\":%.2f,\"max_lot\":%.2f,\"lot_step\":%.2f,\"bars\":%s}",
      symbol, EnumToString(tf), account_id, spread, point, digits, tick_size, tick_value, contract_size, min_lot, max_lot, lot_step, bars_json
   );

   string response = "";
   int code = SendHttpRequest("POST", InpBackendUrl + "/market-data", payload, response);
   if(code == 200 && InpVerboseLogs)
   {
      // Log evaluation if trade was triggered
      if(StringFind(response, "ORDER_CREATED") != -1)
      {
         PrintFormat("[STRATEGY] Signal generated & Order placed! %s", response);
      }
   }
}

//+------------------------------------------------------------------+
//| Expert initialization function                                   |
//+------------------------------------------------------------------+
int OnInit()
{
   Print("=================================================");
   Print(" MT5 AUTOMATED TRADING SYSTEM - BRIDGE EA START");
   PrintFormat(" Account: %d | Broker: %s", m_account.Login(), m_account.Company());
   PrintFormat(" Backend URL: %s", InpBackendUrl);
   PrintFormat(" Magic Number: %d", InpMagicNumber);
   Print("=================================================");

   for(int i = 0; i < 100; i++) g_processed_requests[i] = "";

   m_trade.SetExpertMagicNumber(InpMagicNumber);
   m_trade.SetDeviationInPoints(InpMaxSlippage);

   // Configure 1-second high-precision timer
   EventSetTimer(1);

   // Initial sync
   SendHeartbeat();
   g_last_heartbeat_ms = GetTickCount64();

   return(INIT_SUCCEEDED);

}

//+------------------------------------------------------------------+
//| Expert deinitialization function                                 |
//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
   EventKillTimer();
   PrintFormat("[SHUTDOWN] EA bridge stopped. Reason: %d", reason);
}

//+------------------------------------------------------------------+
//| Expert timer function                                            |
//+------------------------------------------------------------------+
void OnTimer()
{
   ulong now_ms = GetTickCount64();

   // 1. Periodic Heartbeat (runs based on system elapsed milliseconds)
   if(now_ms - g_last_heartbeat_ms >= (ulong)(InpHeartbeatSeconds * 1000))
   {
      SendHeartbeat();
      g_last_heartbeat_ms = now_ms;
   }

   // 2. Periodic Position Synchronization (Fast 1s sync when positions are active)
   ulong sync_interval = (PositionsTotal() > 0) ? 1000 : (ulong)(InpHeartbeatSeconds * 1000);
   if(now_ms - g_last_position_sync_ms >= sync_interval)
   {
      SyncPositions();
      g_last_position_sync_ms = now_ms;
   }

   // 3. Periodic Order Dispatch Polling
   if(now_ms - g_last_order_poll_ms >= (ulong)(InpPollOrdersSeconds * 1000))
   {
      PollPendingOrders();
      g_last_order_poll_ms = now_ms;
   }

   // 4. Periodic Market Strategy Evaluation
   if(now_ms - g_last_market_analysis_ms >= (ulong)(InpAnalyzeIntervalSeconds * 1000))
   {
      SendMarketDataAnalysis();
      g_last_market_analysis_ms = now_ms;
   }
}

//+------------------------------------------------------------------+
//| Expert tick function                                             |
//+------------------------------------------------------------------+
void OnTick()
{
   ulong now_ms = GetTickCount64();
   if(now_ms - g_last_order_poll_ms >= (ulong)(InpPollOrdersSeconds * 1000))
   {
      PollPendingOrders();
      g_last_order_poll_ms = now_ms;
   }

   // Fast live tick position sync (1s throttle) when active positions exist
   if(PositionsTotal() > 0 && (now_ms - g_last_position_sync_ms >= 1000))
   {
      SyncPositions();
      g_last_position_sync_ms = now_ms;
   }
}
