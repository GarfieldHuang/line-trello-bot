/**
 * ChatGPT 授權的自動續命。
 *
 * codexAccessToken_（Llm.gs）只在有人用 /ask、/summary 時才換發，
 * 好幾週沒人用的話，refresh token 可能因為太久沒動而失效，下次一用就壞。
 * 這裡每天檢查一次，access token 快到期（24 小時內）就主動換發。
 *
 * 不每次都強制換發：OpenAI 有 earliest_refresh_at 最短間隔限制，太頻繁會被拒。
 *
 * 第一次使用：在編輯器手動執行一次 setupTokenKeepAlive()，建立每日觸發器。
 * 放在獨立檔案，沒有修改 Llm.gs。
 */

var KEEPALIVE_RENEW_BEFORE = 24 * 3600;   // 秒；剩不到這麼久就換發

/** 每日觸發器呼叫：快到期才換發，換發失敗就寫進 KEEPALIVE_LAST 讓人看得到 */
function keepTokenAlive() {
  var P = PropertiesService.getScriptProperties();
  var now = Math.floor(new Date().getTime() / 1000);
  var stamp = Utilities.formatDate(new Date(), 'Asia/Taipei', 'yyyy-MM-dd HH:mm');

  if (!P.getProperty('OPENAI_REFRESH_TOKEN')) {
    P.setProperty('KEEPALIVE_LAST', stamp + '　略過：沒有設定 OPENAI_REFRESH_TOKEN');
    return;
  }

  var expiresAt = parseFloat(P.getProperty('OPENAI_ACCESS_EXPIRES_AT') || '0');
  var left = expiresAt - now;
  if (left > KEEPALIVE_RENEW_BEFORE) {
    P.setProperty('KEEPALIVE_LAST', stamp + '　不需換發，access token 還有 ' + Math.round(left / 3600) + ' 小時');
    return;
  }

  // 清掉快取與已存的 access token，逼 codexAccessToken_ 走 refresh 流程
  CacheService.getScriptCache().remove('CODEX_AT');
  P.deleteProperty('OPENAI_ACCESS_TOKEN');
  P.deleteProperty('OPENAI_ACCESS_EXPIRES_AT');

  try {
    codexAccessToken_();
    var newExp = parseFloat(P.getProperty('OPENAI_ACCESS_EXPIRES_AT') || '0');
    P.setProperty('KEEPALIVE_LAST', stamp + '　已換發，新的 access token 到 ' +
      Utilities.formatDate(new Date(newExp * 1000), 'Asia/Taipei', 'yyyy-MM-dd HH:mm'));
  } catch (err) {
    P.setProperty('KEEPALIVE_LAST', stamp + '　換發失敗：' + String(err).slice(0, 300));
    throw err;   // 讓 Apps Script 寄失敗通知信給你
  }
}

/** 手動執行一次：建立每日觸發器（重複執行不會建立第二個） */
function setupTokenKeepAlive() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'keepTokenAlive') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('keepTokenAlive').timeBased().everyDays(1).atHour(6).create();
  keepTokenAlive();
  console.log('每日觸發器已建立（每天早上 6 點左右）。\n本次檢查結果：' +
    PropertiesService.getScriptProperties().getProperty('KEEPALIVE_LAST'));
}

/** 看最近一次自動續命的結果 */
function showTokenKeepAlive() {
  var P = PropertiesService.getScriptProperties();
  var exp = parseFloat(P.getProperty('OPENAI_ACCESS_EXPIRES_AT') || '0');
  console.log('最近一次檢查：' + (P.getProperty('KEEPALIVE_LAST') || '（還沒跑過）') +
    '\n目前 access token 到期：' +
    (exp ? Utilities.formatDate(new Date(exp * 1000), 'Asia/Taipei', 'yyyy-MM-dd HH:mm') : '（沒有）'));
}
