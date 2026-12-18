# -*- coding: utf-8 -*-
"""把仍整句照抄 en-US 的长句改成各语言草案。未完成人工语言审校。"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LANGS = ["ja", "ko", "de", "fr", "es", "it", "pt-BR", "pt-PT", "ru", "tr", "id", "vi"]
KEEP = {"skyrocket", "dock", "http", "https", "beta", "github", "macos", "zip", "url", "json", "ok"}
LETTER = re.compile(r"[A-Za-z\u00C0-\u024F\u0400-\u04FF\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]")
S2T = str.maketrans({
    '东': '東',
    '丢': '丟',
    '个': '個',
    '临': '臨',
    '为': '為',
    '产': '產',
    '从': '從',
    '传': '傳',
    '体': '體',
    '余': '餘',
    '们': '們',
    '价': '價',
    '会': '會',
    '仅': '僅',
    '关': '關',
    '内': '內',
    '写': '寫',
    '准': '準',
    '减': '減',
    '凭': '憑',
    '则': '則',
    '刚': '剛',
    '删': '刪',
    '别': '別',
    '制': '製',
    '务': '務',
    '动': '動',
    '协': '協',
    '卫': '衛',
    '历': '歷',
    '参': '參',
    '发': '發',
    '号': '號',
    '后': '後',
    '吗': '嗎',
    '启': '啟',
    '响': '響',
    '唤': '喚',
    '图': '圖',
    '坏': '壞',
    '块': '塊',
    '备': '備',
    '复': '復',
    '头': '頭',
    '夹': '夾',
    '实': '實',
    '宽': '寬',
    '对': '對',
    '导': '導',
    '将': '將',
    '层': '層',
    '属': '屬',
    '帧': '幀',
    '帮': '幫',
    '并': '並',
    '应': '應',
    '开': '開',
    '异': '異',
    '弃': '棄',
    '张': '張',
    '弹': '彈',
    '当': '當',
    '录': '錄',
    '径': '徑',
    '态': '態',
    '总': '總',
    '户': '戶',
    '执': '執',
    '扰': '擾',
    '护': '護',
    '报': '報',
    '损': '損',
    '换': '換',
    '据': '據',
    '摄': '攝',
    '数': '數',
    '断': '斷',
    '无': '無',
    '旧': '舊',
    '时': '時',
    '显': '顯',
    '暂': '暫',
    '机': '機',
    '权': '權',
    '条': '條',
    '来': '來',
    '构': '構',
    '标': '標',
    '桥': '橋',
    '检': '檢',
    '残': '殘',
    '没': '沒',
    '测': '測',
    '涨': '漲',
    '游': '遊',
    '滞': '滯',
    '满': '滿',
    '点': '點',
    '状': '狀',
    '独': '獨',
    '环': '環',
    '现': '現',
    '电': '電',
    '盘': '盤',
    '码': '碼',
    '确': '確',
    '离': '離',
    '称': '稱',
    '稳': '穩',
    '签': '簽',
    '类': '類',
    '约': '約',
    '级': '級',
    '组': '組',
    '经': '經',
    '结': '結',
    '给': '給',
    '络': '絡',
    '绝': '絕',
    '统': '統',
    '继': '繼',
    '绪': '緒',
    '续': '續',
    '维': '維',
    '缓': '緩',
    '编': '編',
    '网': '網',
    '联': '聯',
    '脑': '腦',
    '脱': '脫',
    '脸': '臉',
    '获': '獲',
    '见': '見',
    '规': '規',
    '视': '視',
    '览': '覽',
    '触': '觸',
    '计': '計',
    '认': '認',
    '议': '議',
    '记': '記',
    '许': '許',
    '设': '設',
    '访': '訪',
    '证': '證',
    '识': '識',
    '诉': '訴',
    '诊': '診',
    '试': '試',
    '话': '話',
    '该': '該',
    '误': '誤',
    '说': '說',
    '请': '請',
    '读': '讀',
    '调': '調',
    '贝': '貝',
    '败': '敗',
    '贴': '貼',
    '资': '資',
    '软': '軟',
    '载': '載',
    '较': '較',
    '辑': '輯',
    '输': '輸',
    '边': '邊',
    '达': '達',
    '过': '過',
    '运': '運',
    '还': '還',
    '这': '這',
    '进': '進',
    '远': '遠',
    '连': '連',
    '选': '選',
    '遗': '遺',
    '钟': '鐘',
    '钱': '錢',
    '锁': '鎖',
    '错': '錯',
    '键': '鍵',
    '镜': '鏡',
    '长': '長',
    '门': '門',
    '闭': '閉',
    '问': '問',
    '间': '間',
    '闸': '閘',
    '队': '隊',
    '际': '際',
    '隐': '隱',
    '项': '項',
    '顺': '順',
    '须': '須',
    '预': '預',
    '频': '頻',
    '题': '題',
    '馈': '饋',
    '验': '驗',
    '与': '與',
    '于': '於',
    '云': '雲',
    '亚': '亞',
    '仪': '儀',
    '优': '優',
    '储': '儲',
    '儿': '兒',
    '党': '黨',
    '兰': '蘭',
    '养': '養',
    '兽': '獸',
    '册': '冊',
    '农': '農',
    '冯': '馮',
    '冲': '衝',
    '决': '決',
    '况': '況',
    '冻': '凍',
    '净': '淨',
    '几': '幾',
    '凤': '鳳',
    '击': '擊',
    '划': '劃',
    '刘': '劉',
    '创': '創',
    '剂': '劑',
    '办': '辦',
    '励': '勵',
    '劲': '勁',
    '劳': '勞',
    '势': '勢',
    '医': '醫',
    '华': '華',
    '单': '單',
    '卖': '賣',
    '占': '佔',
    '却': '卻',
    '厂': '廠',
    '厅': '廳',
    '压': '壓',
    '厌': '厭',
    '县': '縣',
    '双': '雙',
    '变': '變',
    '叠': '疊',
    '口': '口',
    '只': '只',
    '台': '臺',
    '叶': '葉',
    '叹': '嘆',
    '吓': '嚇',
    '听': '聽',
    '吴': '吳',
    '哑': '啞',
    '喷': '噴',
    '嘱': '囑',
    '国': '國',
    '圆': '圓',
    '圣': '聖',
    '场': '場',
    '坚': '堅',
    '坛': '壇',
    '垒': '壘',
    '垫': '墊',
    '垦': '墾',
    '声': '聲',
    '处': '處',
    '够': '夠',
    '夺': '奪',
    '奋': '奮',
    '妇': '婦',
    '妈': '媽',
    '审': '審',
    '寻': '尋',
    '尔': '爾',
    '尘': '塵',
    '尝': '嘗',
    '届': '屆',
    '岁': '歲',
    '岂': '豈',
    '岛': '島',
    '岭': '嶺',
    '币': '幣',
    '师': '師',
    '帐': '帳',
    '带': '帶',
    '干': '幹',
    '广': '廣',
    '弥': '彌',
    '弯': '彎',
    '彻': '徹',
    '忆': '憶',
    '忧': '憂',
    '怀': '懷',
    '恋': '戀',
    '恒': '恆',
    '恶': '惡',
    '恼': '惱',
    '悬': '懸',
    '惊': '驚',
    '惯': '慣',
    '惩': '懲',
    '愿': '願',
    '戏': '戲',
    '扩': '擴',
    '扫': '掃',
    '扬': '揚',
    '担': '擔',
    '拟': '擬',
    '拥': '擁',
    '择': '擇',
    '挂': '掛',
    '挡': '擋',
    '挣': '掙',
    '挥': '揮',
    '捞': '撈',
    '捡': '撿',
    '摆': '擺',
    '摇': '搖',
    '摊': '攤',
    '旷': '曠',
    '术': '術',
    '杀': '殺',
    '杂': '雜',
    '杨': '楊',
    '极': '極',
    '枢': '樞',
    '枣': '棗',
    '枪': '槍',
    '枫': '楓',
    '栈': '棧',
    '栋': '棟',
    '栏': '欄',
    '树': '樹',
    '样': '樣',
    '楼': '樓',
    '欢': '歡',
    '欧': '歐',
    '毕': '畢',
    '气': '氣',
    '汇': '匯',
    '汉': '漢',
    '汤': '湯',
    '沟': '溝',
    '沪': '滬',
    '泻': '瀉',
    '泽': '澤',
    '洁': '潔',
    '济': '濟',
    '浓': '濃',
    '涩': '澀',
    '渊': '淵',
    '渔': '漁',
    '溃': '潰',
    '渐': '漸',
    '温': '溫',
    '湾': '灣',
    '湿': '濕',
    '滤': '濾',
    '滥': '濫',
    '滨': '濱',
    '滩': '灘',
    '潜': '潛',
    '澜': '瀾',
    '灯': '燈',
    '灵': '靈',
    '灾': '災',
    '炉': '爐',
    '烂': '爛',
    '热': '熱',
    '烧': '燒',
    '爷': '爺',
    '猎': '獵',
    '玺': '璽',
    '画': '畫',
    '畅': '暢',
    '疗': '療',
    '疯': '瘋',
    '疮': '瘡',
    '痒': '癢',
    '礼': '禮',
    '种': '種',
    '积': '積',
    '穷': '窮',
    '窍': '竅',
    '竞': '競',
    '笔': '筆',
    '简': '簡',
    '粮': '糧',
    '紧': '緊',
    '纠': '糾',
    '红': '紅',
    '纪': '紀',
    '纯': '純',
    '纱': '紗',
    '纲': '綱',
    '纳': '納',
    '纵': '縱',
    '纷': '紛',
    '纸': '紙',
    '纹': '紋',
    '纺': '紡',
    '纽': '紐',
    '线': '線',
    '细': '細',
    '织': '織',
    '终': '終',
    '绊': '絆',
    '绍': '紹',
    '绕': '繞',
    '绘': '繪',
    '绩': '績',
    '绵': '綿',
    '综': '綜',
    '缘': '緣',
    '缝': '縫',
    '缠': '纏',
    '缩': '縮',
    '罗': '羅',
    '罚': '罰',
    '罢': '罷',
    '聪': '聰',
    '肃': '肅',
    '肠': '腸',
    '肤': '膚',
    '肾': '腎',
    '肿': '腫',
    '胀': '脹',
    '胆': '膽',
    '胜': '勝',
    '胡': '胡',
    '脉': '脈',
    '脚': '腳',
    '腊': '臘',
    '腾': '騰',
    '舆': '輿',
    '舰': '艦',
    '艺': '藝',
    '节': '節',
    '芦': '蘆',
    '苍': '蒼',
    '苏': '蘇',
    '范': '範',
    '荐': '薦',
    '荣': '榮',
    '药': '藥',
    '莹': '瑩',
    '营': '營',
    '萧': '蕭',
    '萨': '薩',
    '落': '落',
    '着': '著',
    '蓝': '藍',
    '蕴': '蘊',
    '虑': '慮',
    '虚': '虛',
    '虫': '蟲',
    '虽': '雖',
    '虾': '蝦',
    '蚀': '蝕',
    '蚁': '蟻',
    '蛮': '蠻',
    '蜡': '蠟',
    '衅': '釁',
    '补': '補',
    '表': '表',
    '衬': '襯',
    '袭': '襲',
    '装': '裝',
    '观': '觀',
    '觉': '覺',
    '订': '訂',
    '讨': '討',
    '让': '讓',
    '讯': '訊',
    '讲': '講',
    '论': '論',
    '词': '詞',
    '译': '譯',
    '详': '詳',
    '语': '語',
    '诸': '諸',
    '课': '課',
    '谁': '誰',
    '谈': '談',
    '谋': '謀',
    '谎': '謊',
    '谢': '謝',
    '谣': '謠',
    '谨': '謹',
    '谱': '譜',
    '负': '負',
    '贡': '貢',
    '财': '財',
    '责': '責',
    '货': '貨',
    '质': '質',
    '贩': '販',
    '贪': '貪',
    '购': '購',
    '贮': '貯',
    '贯': '貫',
    '贵': '貴',
    '贷': '貸',
    '贸': '貿',
    '费': '費',
    '贺': '賀',
    '赌': '賭',
    '赖': '賴',
    '赚': '賺',
    '赛': '賽',
    '赞': '贊',
    '赠': '贈',
    '赢': '贏',
    '赵': '趙',
    '趋': '趨',
    '跃': '躍',
    '践': '踐',
    '踪': '蹤',
    '车': '車',
    '轨': '軌',
    '转': '轉',
    '轮': '輪',
    '辅': '輔',
    '辆': '輛',
    '辈': '輩',
    '辩': '辯',
    '迁': '遷',
    '违': '違',
    '迟': '遲',
    '适': '適',
    '递': '遞',
    '逻': '邏',
    '邮': '郵',
    '邻': '鄰',
    '郑': '鄭',
    '释': '釋',
    '里': '裡',
    '钢': '鋼',
    '铁': '鐵',
    '铃': '鈴',
    '铜': '銅',
    '银': '銀',
    '销': '銷',
    '闪': '閃',
    '阅': '閱',
    '阳': '陽',
    '阴': '陰',
    '阵': '陣',
    '陆': '陸',
    '陈': '陳',
    '险': '險',
    '难': '難',
    '雾': '霧',
    '静': '靜',
    '面': '麵',
    '页': '頁',
    '顶': '頂',
    '领': '領',
    '额': '額',
    '风': '風',
    '飞': '飛',
    '饭': '飯',
    '饮': '飲',
    '饰': '飾',
    '饱': '飽',
    '饲': '飼',
    '馆': '館',
    '马': '馬',
    '驱': '驅',
    '驶': '駛',
    '驻': '駐',
    '驾': '駕',
    '骑': '騎',
    '骗': '騙',
    '骚': '騷',
    '鱼': '魚',
    '鲁': '魯',
    '鲜': '鮮',
    '鸟': '鳥',
    '鸡': '雞',
    '鸣': '鳴',
    '鸦': '鴉',
    '鸭': '鴨',
    '鸿': '鴻',
    '鹅': '鵝',
    '鹤': '鶴',
    '麦': '麥',
    '黄': '黃',
    '齐': '齊',
    '齿': '齒',
    '龄': '齡',
    '龙': '龍',
    '龟': '龜',
})

# 草案词表。空着的格子稍后由脚本报告，不在这里假装已审校。
RAW = r"""
the|その|그|der|le|el|il|o|o|||yang|
is|は|은|ist|est|es|è|é|é|это|dır|adalah|là
not|ない|아님|nicht|pas|no|non|não|não|не|değil|tidak|không
update|アップデート|업데이트|Aktualisierung|mise à jour|actualización|aggiornamento|atualização|atualização|обновление|güncelleme|pembaruan|bản cập nhật
price|価格|가격|Preis|prix|precio|prezzo|preço|preço|цена|fiyat|harga|giá
to|へ|로|zu|à|a|a|para|para|к|için|ke|đến
be|である|이다|sein|être|ser|essere|ser|ser|быть|olmak|menjadi|là
and|と|그리고|und|et|y|e|e|e|и|ve|dan|và
feedback|フィードバック|피드백|Rückmeldung|retour|comentario|segnalazione|comentário|comentário|отзыв|geri bildirim|masukan|phản hồi
a|一つの|한|ein|un|un|un|um|um|один|bir|sebuah|một
or|または|또는|oder|ou|o|o|ou|ou|или|veya|atau|hoặc
for|ための|위한|für|pour|para|per|para|para|для|için|untuk|cho
again|再|다시|erneut|encore|otra vez|di nuovo|de novo|de novo|снова|yeniden|lagi|lại
could|できる|할 수|konnte|pouvait|podía|poteva|podia|podia|мог|olabilirdi|bisa|có thể
camera|カメラ|카메라|Kamera|caméra|cámara|fotocamera|câmera|câmara|камера|kamera|kamera|camera
was|だった|였다|war|était|era|era|era|era|был|idi|adalah|đã
this|この|이|diese|ce|este|questo|este|este|этот|bu|ini|này
in|で|에서|in|dans|en|in|em|em|в|içinde|di|trong
it|それ|그것|es|il|ello|esso|isso|isso|это|o|itu|nó
package|パッケージ|패키지|Paket|paquet|paquete|pacchetto|pacote|pacote|пакет|paket|paket|gói
download|ダウンロード|다운로드|Download|téléchargement|descarga|download|transferência|transferência|загрузка|indirme|unduh|tải xuống
invalid|無効|잘못됨|ungültig|invalide|no válido|non valido|inválido|inválido|недействительно|geçersiz|tidak valid|không hợp lệ
are|です|입니다|sind|sont|son|sono|são|são|суть|dır|adalah|là
seconds|秒|초|Sekunden|secondes|segundos|secondi|segundos|segundos|секунд|saniye|detik|giây
version|バージョン|버전|Version|version|versión|versione|versão|versão|версия|sürüm|versi|phiên bản
system|システム|시스템|System|système|sistema|sistema|sistema|sistema|система|sistem|sistem|hệ thống
alert|アラート|알림|Hinweis|alerte|alerta|avviso|alerta|alerta|оповещение|uyarı|peringatan|cảnh báo
you|あなた|당신|Sie|vous|usted|tu|você|si|вы|siz|Anda|bạn
window|ウィンドウ|창|Fenster|fenêtre|ventana|finestra|janela|janela|окно|pencere|jendela|cửa sổ
try|試す|시도|versuchen|essayer|intentar|provare|tentar|tentar|пробовать|dene|coba|thử
has|持つ|가짐|hat|a|tiene|ha|tem|tem|имеет|var|punya|có
waiting|待機|대기|warten|attente|espera|attesa|espera|espera|ожидание|bekleme|menunggu|đang chờ
limit|上限|한도|Grenze|limite|límite|limite|limite|limite|предел|sınır|batas|giới hạn
manifest|マニフェスト|매니페스트|Manifest|manifeste|manifiesto|manifesto|manifesto|manifesto|манифест|bildirim|manifes|bản kê
failed|失敗|실패|fehlgeschlagen|échoué|falló|non riuscito|falhou|falhou|не удалось|başarısız|gagal|thất bại
retry|再試行|다시 시도|erneut versuchen|réessayer|reintentar|riprovare|tentar de novo|tentar de novo|повторить|yeniden dene|coba lagi|thử lại
diagnostic|診断|진단|Diagnose|diagnostique|diagnóstico|diagnostica|diagnóstico|diagnóstico|диагностика|tanılama|diagnostik|chẩn đoán
symbol|銘柄|종목|Symbol|symbole|símbolo|simbolo|símbolo|símbolo|символ|sembol|simbol|mã
will|する|할|wird|va|va|verrà|vai|vai|будет|olacak|akan|sẽ
check|確認|확인|prüfen|vérifier|comprobar|controllare|verificar|verificar|проверить|kontrol|periksa|kiểm tra
close|閉じる|닫기|schließen|fermer|cerrar|chiudere|fechar|fechar|закрыть|kapat|tutup|đóng
permission|権限|권한|Berechtigung|autorisation|permiso|permesso|permissão|permissão|разрешение|izin|izin|quyền
last|直近|최근|letzter|dernier|último|ultimo|último|último|последний|son|terakhir|cuối
protection|保護|보호|Schutz|protection|protección|protezione|proteção|proteção|защита|koruma|perlindungan|bảo vệ
original|元の|원래|ursprünglich|d'origine|original|originale|original|original|исходный|özgün|asli|gốc
local|ローカル|로컬|lokal|local|local|locale|local|local|локальный|yerel|lokal|cục bộ
service|サービス|서비스|Dienst|service|servicio|servizio|serviço|serviço|служба|hizmet|layanan|dịch vụ
alerts|アラート|알림|Hinweise|alertes|alertas|avvisi|alertas|alertas|оповещения|uyarılar|peringatan|cảnh báo
saved|保存済み|저장됨|gespeichert|enregistré|guardado|salvato|salvo|guardado|сохранено|kaydedildi|tersimpan|đã lưu
choose|選ぶ|선택|wählen|choisir|elegir|scegliere|escolher|escolher|выбрать|seç|pilih|chọn
previous|前回|이전|vorherig|précédent|anterior|precedente|anterior|anterior|предыдущий|önceki|sebelumnya|trước
unavailable|利用不可|사용할 수 없음|nicht verfügbar|indisponible|no disponible|non disponibile|indisponível|indisponível|недоступно|kullanılamıyor|tidak tersedia|không dùng được
must|必要|해야|muss|doit|debe|deve|deve|deve|должен|gerekir|harus|phải
received|受信|수신|empfangen|reçu|recibido|ricevuto|recebido|recebido|получено|alındı|diterima|đã nhận
upload|アップロード|업로드|hochladen|envoyer|subir|caricare|enviar|enviar|отправить|yükle|unggah|tải lên
save|保存|저장|speichern|enregistrer|guardar|salvare|salvar|guardar|сохранить|kaydet|simpan|lưu
quote|相場|시세|Kurs|cours|cotización|quotazione|cotação|cotação|котировка|fiyat|kutipan|báo giá
first|最初|처음|erste|premier|primero|primo|primeiro|primeiro|первый|ilk|pertama|đầu
count|回数|횟수|Anzahl|nombre|recuento|conteggio|contagem|contagem|счет|sayı|jumlah|số lần
settings|設定|설정|Einstellungen|réglages|ajustes|impostazioni|ajustes|definições|настройки|ayarlar|pengaturan|cài đặt
can|できる|가능|kann|peut|puede|può|pode|pode|может|olabilir|bisa|có thể
format|形式|형식|Format|format|formato|formato|formato|formato|формат|biçim|format|định dạng
read|読む|읽기|lesen|lire|leer|leggere|ler|ler|читать|oku|baca|đọc
open|開く|열기|öffnen|ouvrir|abrir|aprire|abrir|abrir|открыть|aç|buka|mở
app|アプリ|앱|App|app|aplicación|app|aplicativo|aplicação|приложение|uygulama|aplikasi|ứng dụng
error|エラー|오류|Fehler|erreur|error|errore|erro|erro|ошибка|hata|kesalahan|lỗi
prompt|確認|확인|Aufforderung|invite|solicitud|richiesta|pedido|pedido|запрос|istem|permintaan|nhắc
frames|フレーム|프레임|Bilder|images|fotogramas|fotogrammi|quadros|imagens|кадры|kareler|bingkai|khung hình
start|開始|시작|Start|début|inicio|inizio|início|início|старт|başlangıç|mulai|bắt đầu
time|時間|시간|Zeit|temps|tiempo|tempo|tempo|tempo|время|zaman|waktu|thời gian
wait|待つ|대기|warten|attendre|esperar|attendere|esperar|esperar|ждать|bekle|tunggu|chờ
finish|完了|완료|Abschluss|fin|fin|fine|fim|fim|завершение|bitiş|selesai|xong
verification|検証|검증|Prüfung|vérification|verificación|verifica|verificação|verificação|проверка|doğrulama|verifikasi|xác minh
log|ログ|로그|Protokoll|journal|registro|registro|registro|registo|журнал|günlük|log|nhật ký
missing|不足|없음|fehlt|manquant|falta|mancante|ausente|em falta|отсутствует|eksik|hilang|thiếu
only|のみ|만|nur|seulement|solo|solo|apenas|apenas|только|yalnız|hanya|chỉ
face|顔|얼굴|Gesicht|visage|cara|volto|rosto|rosto|лицо|yüz|wajah|khuôn mặt
after|後|후|nach|après|después|dopo|depois|depois|после|sonra|setelah|sau
unknown|不明|알 수 없음|unbekannt|inconnu|desconocido|sconosciuto|desconhecido|desconhecido|неизвестно|bilinmiyor|tidak diketahui|không rõ
keep|保つ|유지|behalten|garder|conservar|tenere|manter|manter|оставить|tut|simpan|giữ
later|後で|나중에|später|plus tard|más tarde|più tardi|mais tarde|mais tarde|позже|sonra|nanti|sau
clear|消去|지우기|löschen|effacer|borrar|cancellare|limpar|limpar|очистить|temizle|hapus|xóa
example|例|예|Beispiel|exemple|ejemplo|esempio|exemplo|exemplo|пример|örnek|contoh|ví dụ
information|情報|정보|Information|information|información|informazione|informação|informação|сведения|bilgi|informasi|thông tin
replace|置換|바꾸기|ersetzen|remplacer|reemplazar|sostituire|substituir|substituir|заменить|değiştir|ganti|thay
confirm|確認|확인|bestätigen|confirmer|confirmar|confermare|confirmar|confirmar|подтвердить|onayla|konfirmasi|xác nhận
name|名前|이름|Name|nom|nombre|nome|nome|nome|имя|ad|nama|tên
detail|詳細|자세히|Detail|détail|detalle|dettaglio|detalhe|detalhe|подробность|ayrıntı|rincian|chi tiết
framework|フレームワーク|프레임워크|Framework|cadre|marco|framework|framework|framework|фреймворк|çerçeve|kerangka|khung
required|必要|필요|erforderlich|requis|requerido|richiesto|necessário|necessário|требуется|gerekli|wajib|bắt buộc
shown|表示|표시|gezeigt|affiché|mostrado|mostrato|mostrado|mostrado|показано|gösterildi|ditampilkan|đã hiện
use|使用|사용|verwenden|utiliser|usar|usare|usar|usar|использовать|kullan|pakai|dùng
write|書き込み|쓰기|schreiben|écrire|escribir|scrivere|escrever|escrever|записать|yaz|tulis|ghi
file|ファイル|파일|Datei|fichier|archivo|file|arquivo|ficheiro|файл|dosya|berkas|tệp
disk|ディスク|디스크|Datenträger|disque|disco|disco|disco|disco|диск|disk|disk|đĩa
second|二人目|두 번째|zweite|deuxième|segunda|seconda|segunda|segunda|второй|ikinci|kedua|thứ hai
person|人|사람|Person|personne|persona|persona|pessoa|pessoa|человек|kişi|orang|người
running|実行中|실행 중|läuft|en cours|en ejecución|in esecuzione|em execução|em execução|выполняется|çalışıyor|berjalan|đang chạy
current|現在|현재|aktuell|actuel|actual|attuale|atual|atual|текущий|geçerli|saat ini|hiện tại
active|有効|활성|aktiv|actif|activo|attivo|ativo|ativo|активный|etkin|aktif|đang bật
available|利用可|사용 가능|verfügbar|disponible|disponible|disponibile|disponível|disponível|доступно|kullanılabilir|tersedia|có sẵn
paused|一時停止|일시중지|pausiert|en pause|en pausa|in pausa|em pausa|em pausa|пауза|duraklatıldı|dijeda|tạm dừng
state|状態|상태|Zustand|état|estado|stato|estado|estado|состояние|durum|status|trạng thái
edge|端|가장자리|Rand|bord|borde|bordo|borda|borda|край|kenar|tepi|mép
checks|確認する|확인합니다|prüft|vérifie|comprueba|controlla|verifica|verifica|проверяет|kontrol eder|memeriksa|kiểm tra
description|説明|설명|Beschreibung|description|descripción|descrizione|descrição|descrição|описание|açıklama|deskripsi|mô tả
problem|問題|문제|Problem|problème|problema|problema|problema|problema|проблема|sorun|masalah|vấn đề
records|記録|기록|Einträge|enregistrements|registros|registri|registos|registos|записи|kayıtlar|catatan|bản ghi
nothing|なし|없음|nichts|rien|nada|niente|nada|nada|ничего|hiç|tidak ada|không có
still|まだ|아직|noch|encore|aún|ancora|ainda|ainda|ещё|hâlâ|masih|vẫn
confirmed|確認済み|확인됨|bestätigt|confirmé|confirmado|confermato|confirmado|confirmado|подтверждено|onaylandı|dikonfirmasi|đã xác nhận
match|一致|일치|Übereinstimmung|correspondance|coincidencia|corrispondenza|correspondência|correspondência|совпадение|eşleşme|cocok|khớp
direction|方向|방향|Richtung|direction|dirección|direzione|direção|direção|направление|yön|arah|hướng
rises|上昇|상승|steigt|monte|sube|sale|sobe|sobe|растёт|yükselir|naik|tăng
falls|下落|하락|fällt|baisse|baja|scende|desce|desce|падает|düşer|turun|giảm
enter|入力|입력|eingeben|saisir|introducir|inserire|inserir|inserir|ввести|gir|masukkan|nhập
number|番号|번호|Nummer|numéro|número|numero|número|número|номер|numara|nomor|số
size|サイズ|크기|Größe|taille|tamaño|dimensione|tamanho|tamanho|размер|boyut|ukuran|kích thước
release|リリース|릴리스|Release|version|versión|versione|versão|versão|выпуск|sürüm|rilis|bản phát hành
folder|フォルダ|폴더|Ordner|dossier|carpeta|cartella|pasta|pasta|папка|klasör|folder|thư mục
code|コード|코드|Code|code|código|codice|código|código|код|kod|kode|mã
field|欄|칸|Feld|champ|campo|campo|campo|campo|поле|alan|kolom|ô
network|ネットワーク|네트워크|Netzwerk|réseau|red|rete|rede|rede|сеть|ağ|jaringan|mạng
upper|上半身|상반신|Oberkörper|haut du corps|parte superior|busto|parte de cima|parte de cima|верх|üst|bagian atas|phần trên
body|体|몸|Körper|corps|cuerpo|corpo|corpo|corpo|тело|gövde|tubuh|thân
session|セッション|세션|Sitzung|session|sesión|sessione|sessão|sessão|сеанс|oturum|sesi|phiên
collapsed|収納|최소화|eingeklappt|réduit|recollido|ridotto|recolhido|recolhido|свёрнуто|küçültüldü|diciutkan|đã thu
minutes|分|분|Minuten|minutes|minutos|minuti|minutos|minutos|минут|dakika|menit|phút
action|操作|동작|Aktion|action|acción|azione|ação|ação|действие|eylem|tindakan|thao tác
menu|メニュー|메뉴|Menü|menu|menú|menu|menu|menu|меню|menü|menu|menu
stopped|停止|중지|gestoppt|arrêté|detenido|fermato|parado|parado|остановлено|durdu|berhenti|đã dừng
frame|フレーム|프레임|Bild|image|fotograma|fotogramma|quadro|imagem|кадр|kare|bingkai|khung
percent|パーセント|퍼센트|Prozent|pour cent|por ciento|percento|por cento|por cento|процент|yüzde|persen|phần trăm
record|記録|기록|Eintrag|enregistrement|registro|registrazione|registo|registo|запись|kayıt|catatan|bản ghi
send|送る|보내기|senden|envoyer|enviar|inviare|enviar|enviar|отправить|gönder|kirim|gửi
collected|収集済み|수집됨|gesammelt|collecté|recopilado|raccolto|recolhido|recolhido|собрано|toplandı|dikumpulkan|đã thu
receipt|受領|접수|Empfang|accusé|recibo|ricevuta|recibo|recibo|квитанция|alındı|tanda terima|biên nhận
new|新しい|새|neu|nouveau|nuevo|nuovo|novo|novo|новый|yeni|baru|mới
contact|連絡|연락|Kontakt|contact|contacto|contatto|contacto|contacto|контакт|iletişim|kontak|liên hệ
maintainer|保守者|유지관리자|Betreuer|mainteneur|mantenedor|manutentore|mantenedor|mantenedor|сопровождающий|bakımcı|pemelihara|người bảo trì
characters|文字|글자|Zeichen|caractères|caracteres|caratteri|caracteres|caracteres|символы|karakter|karakter|ký tự
blocked|拒否|차단|blockiert|bloqué|bloqueado|bloccato|bloqueado|bloqueado|заблокировано|engellendi|diblokir|bị chặn
quit|終了|종료|beenden|quitter|salir|esci|sair|sair|выйти|çık|keluar|thoát
protocol|プロトコル|프로토콜|Protokoll|protocole|protocolo|protocollo|protocolo|protocolo|протокол|protokol|protokol|giao thức
busy|混雑|바쁨|beschäftigt|occupé|ocupado|occupato|ocupado|ocupado|занято|meşgul|sibuk|bận
panel|パネル|패널|Bereich|panneau|panel|pannello|painel|painel|панель|panel|panel|bảng
permissions|権限|권한|Berechtigungen|autorisations|permisos|permessi|permissões|permissões|разрешения|izinler|izin|quyền
changed|変更|변경|geändert|modifié|cambiado|cambiato|alterado|alterado|изменено|değişti|berubah|đã đổi
cache|キャッシュ|캐시|Cache|cache|caché|cache|cache|cache|кэш|önbellek|cache|bộ nhớ đệm
connect|接続|연결|verbinden|connecter|conectar|connettere|ligar|ligar|подключить|bağlan|sambungkan|kết nối
text|テキスト|텍스트|Text|texte|texto|testo|texto|texto|текст|metin|teks|văn bản
roll|ロールバック|롤백|zurücksetzen|revenir|revertir|ripristinare|reverter|reverter|откат|geri al|kembalikan|hoàn tác
helper|補助|도우미|Helfer|assistant|ayudante|assistente|ajudante|ajudante|помощник|yardımcı|pembantu|trợ giúp
address|アドレス|주소|Adresse|adresse|dirección|indirizzo|endereço|endereço|адрес|adres|alamat|địa chỉ
old|古い|이전|alt|ancien|antiguo|vecchio|antigo|antigo|старый|eski|lama|cũ
started|開始した|시작함|gestartet|démarré|iniciado|avviato|iniciado|iniciado|запущено|başladı|dimulai|đã bắt đầu
path|パス|경로|Pfad|chemin|ruta|percorso|caminho|caminho|путь|yol|jalur|đường dẫn
applications|アプリケーション|애플리케이션|Programme|applications|aplicaciones|applicazioni|aplicativos|aplicações|приложения|uygulamalar|aplikasi|ứng dụng
calendar|カレンダー|달력|Kalender|calendrier|calendario|calendario|calendário|calendário|календарь|takvim|kalender|lịch
now|今|지금|jetzt|maintenant|ahora|ora|agora|agora|сейчас|şimdi|sekarang|bây giờ
showing|表示中|표시 중|zeigt|affiche|muestra|mostra|mostra|mostra|показывает|gösteriyor|menampilkan|đang hiện
cancel|キャンセル|취소|abbrechen|annuler|cancelar|annulla|cancelar|cancelar|отмена|iptal|batal|hủy
replacement|置換|교체|Ersatz|remplacement|reemplazo|sostituzione|substituição|substituição|замена|değişim|penggantian|thay thế
found|見つかった|찾음|gefunden|trouvé|encontrado|trovato|encontrado|encontrado|найдено|bulundu|ditemukan|đã tìm
show|表示|표시|anzeigen|afficher|mostrar|mostrare|mostrar|mostrar|показать|göster|tampilkan|hiện
detection|検出|감지|Erkennung|détection|detección|rilevamento|deteção|deteção|обнаружение|algılama|deteksi|phát hiện
input|入力|입력|Eingabe|entrée|entrada|ingresso|entrada|entrada|ввод|girdi|masukan|đầu vào
device|デバイス|기기|Gerät|appareil|dispositivo|dispositivo|dispositivo|dispositivo|устройство|aygıt|perangkat|thiết bị
refused|拒否|거부|abgelehnt|refusé|rechazado|rifiutato|recusado|recusado|отклонено|reddedildi|ditolak|từ chối
created|作成|생성|erstellt|créé|creado|creato|criado|criado|создано|oluşturuldu|dibuat|đã tạo
when|とき|때|wenn|quand|cuando|quando|quando|quando|когда|zaman|ketika|khi
support|対応|지원|Unterstützung|prise en charge|soporte|supporto|suporte|suporte|поддержка|destek|dukungan|hỗ trợ
collapse|収納|최소화|einklappen|réduire|recoger|ridurre|recolher|recolher|свернуть|küçült|ciutkan|thu lại
see|見る|보기|sehen|voir|ver|vedere|ver|ver|смотреть|bak|lihat|xem
presence|在席|재실|Anwesenheit|présence|presencia|presenza|presença|presença|присутствие|varlık|kehadiran|hiện diện
guard|ガード|가드|Wächter|garde|guarda|guardia|guarda|guarda|защита|koruma|penjaga|bảo vệ
mode|モード|모드|Modus|mode|modo|modalità|modo|modo|режим|mod|mode|chế độ
click|クリック|클릭|klicken|cliquer|pulsar|fare clic|clicar|clicar|нажать|tıkla|klik|nhấp
requested|要求済み|요청됨|angefragt|demandé|solicitado|richiesto|pedido|pedido|запрошено|istendi|diminta|đã yêu cầu
about|約|약|etwa|environ|unos|circa|cerca de|cerca de|около|yaklaşık|sekitar|khoảng
every|毎|마다|jede|chaque|cada|ogni|cada|cada|каждый|her|setiap|mỗi
interval|間隔|간격|Intervall|intervalle|intervalo|intervallo|intervalo|intervalo|интервал|aralık|interval|khoảng cách
more|以上|이상|mehr|plus|más|più|mais|mais|больше|daha|lebih|thêm
inside|内側|안쪽|innen|à l'intérieur|dentro|dentro|dentro|dentro|внутри|içinde|di dalam|bên trong
radius|半径|반경|Radius|rayon|radio|raggio|raio|raio|радиус|yarıçap|radius|bán kính
resume|再開|재개|fortsetzen|reprendre|reanudar|riprendere|retomar|retomar|возобновить|sürdür|lanjutkan|tiếp tục
class|クラス|클래스|Klasse|classe|clase|classe|classe|classe|класс|sınıf|kelas|lớp
occurred|発生|발생|aufgetreten|survenu|ocurrido|verificato|ocorrido|ocorrido|произошло|oldu|terjadi|đã xảy ra
reason|理由|이유|Grund|raison|motivo|motivo|motivo|motivo|причина|neden|alasan|lý do
width|幅|너비|Breite|largeur|ancho|larghezza|largura|largura|ширина|genişlik|lebar|chiều rộng
video|ビデオ|비디오|Video|vidéo|vídeo|video|vídeo|vídeo|видео|video|video|video
output|出力|출력|Ausgabe|sortie|salida|uscita|saída|saída|вывод|çıktı|keluaran|đầu ra
allow|許可|허용|erlauben|autoriser|permitir|consentire|permitir|permitir|разрешить|izin ver|izinkan|cho phép
progress|進捗|진행|Fortschritt|progression|progreso|avanzamento|progresso|progresso|ход|ilerleme|kemajuan|tiến độ
logs|ログ|로그|Protokolle|journaux|registros|registri|registos|registos|журналы|günlükler|log|nhật ký
feature|機能|기능|Funktion|fonction|función|funzione|função|função|функция|özellik|fitur|tính năng
credentials|資格情報|자격 증명|Zugangsdaten|identifiants|credenciales|credenziali|credenciais|credenciais|учетные данные|kimlik bilgileri|kredensial|thông tin đăng nhập
fields|欄|칸|Felder|champs|campos|campi|campos|campos|поля|alanlar|kolom|ô
removed|除去|제거|entfernt|retiré|eliminado|rimosso|removido|removido|удалено|kaldırıldı|dihapus|đã xóa
context|文脈|맥락|Kontext|contexte|contexto|contesto|contexto|contexto|контекст|bağlam|konteks|ngữ cảnh
describe|説明する|설명|beschreiben|décrire|describir|descrivere|descrever|descrever|описать|açıkla|jelaskan|mô tả
happened|起きた|발생|passiert|arrivé|ocurrido|successo|aconteceu|aconteceu|случилось|oldu|terjadi|đã xảy ra
result|結果|결과|Ergebnis|résultat|resultado|risultato|resultado|resultado|результат|sonuç|hasil|kết quả
reference|参照|참조|Referenz|référence|referencia|riferimento|referência|referência|ссылка|başvuru|referensi|tham chiếu
submit|送信|제출|senden|envoyer|enviar|inviare|enviar|enviar|отправить|gönder|kirim|gửi
target|目標|목표|Ziel|cible|objetivo|obiettivo|alvo|alvo|цель|hedef|target|mục tiêu
above|上|위|über|au-dessus|por encima|sopra|acima|acima|выше|üstünde|di atas|trên
add|追加|추가|hinzufügen|ajouter|añadir|aggiungere|adicionar|adicionar|добавить|ekle|tambah|thêm
triggered|発動済み|발동됨|ausgelöst|déclenché|activado|attivato|acionado|acionado|сработало|tetiklendi|terpicu|đã kích hoạt
apply|適用|적용|übernehmen|appliquer|aplicar|applica|aplicar|aplicar|применить|uygula|terapkan|áp dụng
below|下|아래|unter|en dessous|por debajo|sotto|abaixo|abaixo|ниже|altında|di bawah|dưới
delete|削除|삭제|löschen|supprimer|eliminar|elimina|excluir|eliminar|удалить|sil|hapus|xóa
valid|有効|유효|gültig|valide|válido|valido|válido|válido|действительный|geçerli|valid|hợp lệ
boundary|境界|경계|Grenze|limite|límite|limite|limite|limite|граница|sınır|batas|ranh giới
source|ソース|소스|Quelle|source|fuente|fonte|fonte|fonte|источник|kaynak|sumber|nguồn
checked|確認済み|확인됨|geprüft|vérifié|comprobado|controllato|verificado|verificado|проверено|kontrol edildi|diperiksa|đã kiểm
cancelled|取消済み|취소됨|abgebrochen|annulé|cancelado|annullato|cancelado|cancelado|отменено|iptal edildi|dibatalkan|đã hủy
updates|アップデート|업데이트|Aktualisierungen|mises à jour|actualizaciones|aggiornamenti|atualizações|atualizações|обновления|güncellemeler|pembaruan|bản cập nhật
raw|生|원문|roh|brut|sin procesar|grezzo|bruto|bruto|сырой|ham|mentah|thô
downloaded|ダウンロード済み|다운로드됨|heruntergeladen|téléchargé|descargado|scaricato|transferido|transferido|загружено|indirildi|diunduh|đã tải
safety|安全|안전|Sicherheit|sécurité|seguridad|sicurezza|segurança|segurança|безопасность|güvenlik|keamanan|an toàn
downloading|ダウンロード中|다운로드 중|wird geladen|téléchargement|descargando|download|a transferir|a transferir|загрузка|indiriliyor|mengunduh|đang tải
incomplete|未完了|미완료|unvollständig|incomplet|incompleto|incompleto|incompleto|incompleto|неполно|eksik|belum selesai|chưa xong
expired|期限切れ|만료|abgelaufen|expiré|caducado|scaduto|expirado|expirado|истекло|süresi doldu|kedaluwarsa|hết hạn
response|応答|응답|Antwort|réponse|respuesta|risposta|resposta|resposta|ответ|yanıt|respons|phản hồi
total|合計|합계|gesamt|total|total|totale|total|total|всего|toplam|total|tổng
exceeded|超過|초과|überschritten|dépassé|superado|superato|excedido|excedido|превышено|aşıldı|terlampaui|vượt quá
notes|説明|설명|Hinweise|notes|notas|note|notas|notas|заметки|notlar|catatan|ghi chú
item|項目|항목|Punkt|élément|elemento|voce|item|item|пункт|öğe|butir|mục
line|行|줄|Zeile|ligne|línea|riga|linha|linha|строка|satır|baris|dòng
channel|チャネル|채널|Kanal|canal|canal|canale|canal|canal|канал|kanal|saluran|kênh
sequence|順序|순서|Folge|séquence|secuencia|sequenza|sequência|sequência|последовательность|sıra|urutan|thứ tự
signature|署名|서명|Signatur|signature|firma|firma|assinatura|assinatura|подпись|imza|tanda tangan|chữ ký
staging|ステージング|스테이징|Staging|préparation|preparación|preparazione|preparação|preparação|подготовка|hazırlık|penyiapan|chuẩn bị
wrong|正しくない|잘못됨|falsch|incorrect|incorrecto|errato|incorreto|incorreto|неверно|yanlış|salah|sai
launch|起動|실행|Start|lancement|inicio|avvio|início|início|запуск|başlatma|peluncuran|khởi chạy
location|場所|위치|Ort|emplacement|ubicación|posizione|local|localização|место|konum|lokasi|vị trí
export|書き出し|내보내기|Export|exportation|exportación|esportazione|exportação|exportação|экспорт|dışa aktar|ekspor|xuất
exported|書き出した|내보냄|exportiert|exporté|exportado|esportato|exportado|exportado|экспортировано|dışa aktarıldı|diekspor|đã xuất
exporting|書き出し中|내보내는 중|Export läuft|exportation|exportando|esportazione|a exportar|a exportar|экспорт|dışa aktarılıyor|mengekspor|đang xuất
refresh|更新|새로고침|aktualisieren|actualiser|actualizar|aggiorna|atualizar|atualizar|обновить|yenile|segarkan|làm mới
network|ネットワーク|네트워크|Netzwerk|réseau|red|rete|rede|rede|сеть|ağ|jaringan|mạng
optional|任意|선택|optional|facultatif|opcional|facoltativo|opcional|opcional|необязательно|isteğe bağlı|opsional|tùy chọn
view|表示|보기|ansehen|voir|ver|vedere|ver|ver|просмотр|görüntüle|lihat|xem
please|ください|주세요|bitte|veuillez|por favor|per favore|por favor|por favor|пожалуйста|lütfen|silakan|vui lòng
uploading|送信中|업로드 중|wird gesendet|envoi|subiendo|caricamento|a enviar|a enviar|отправка|yükleniyor|mengunggah|đang tải lên
character|文字|글자|Zeichen|caractère|carácter|carattere|caractere|caractere|символ|karakter|karakter|ký tự
problem|問題|문제|Problem|problème|problema|problema|problema|problema|проблема|sorun|masalah|vấn đề
"""

CAMERA = {
    "ja": "顔または上半身から、二人目が映っているかを確認し、映ったら相場ウィンドウを Dock にしまいます。映像はこの Mac のメモリで短時間処理するだけで、保存も送信も、本人確認もしません。",
    "ko": "얼굴이나 상반신으로 두 번째 사람이 보이는지 확인하고, 보이면 시세 창을 Dock으로 넣습니다. 영상은 이 Mac의 메모리에서 잠깐만 처리하며, 저장하거나 올리거나 신원을 확인하지 않습니다.",
    "de": "Prüft, ob eine zweite Person im Bild ist, am Gesicht oder Oberkörper, und legt das Kursfenster ins Dock. Die Bilder werden nur kurz im Speicher dieses Mac verarbeitet. Sie werden nicht gespeichert, hochgeladen oder zur Identifizierung verwendet.",
    "fr": "Vérifie si une deuxième personne apparaît, par le visage ou le haut du corps, et range la fenêtre de cours dans le Dock. Les images sont traitées brièvement en mémoire sur ce Mac. Elles ne sont pas enregistrées, envoyées ni utilisées pour identifier quelqu'un.",
    "es": "Comprueba si aparece una segunda persona, por la cara o la parte superior del cuerpo, y recoge la ventana de cotizaciones en el Dock. Los fotogramas se procesan un momento en la memoria de este Mac. No se guardan, no se envían y no sirven para identificar a nadie.",
    "it": "Controlla se compare una seconda persona, dal volto o dal busto, e mette la finestra delle quotazioni nel Dock. I fotogrammi restano solo un attimo nella memoria di questo Mac. Non vengono salvati, inviati né usati per riconoscere qualcuno.",
    "pt-BR": "Verifica se uma segunda pessoa aparece, pelo rosto ou pela parte de cima do corpo, e recolhe a janela de cotações no Dock. Os quadros são processados por pouco tempo na memória deste Mac. Não são salvos, enviados nem usados para identificar alguém.",
    "pt-PT": "Verifica se aparece uma segunda pessoa, pelo rosto ou pela parte de cima do corpo, e recolhe a janela de cotações para o Dock. As imagens são processadas por pouco tempo na memória deste Mac. Não são guardadas, enviadas nem usadas para identificar alguém.",
    "ru": "Проверяет, появился ли второй человек, по лицу или верхней части тела, и убирает окно котировок в Dock. Кадры недолго обрабатываются в памяти этого Mac. Они не сохраняются, не отправляются и не используются для узнавания личности.",
    "tr": "Yüz veya üst gövdeden ikinci bir kişinin görünüp görünmediğine bakar ve görünürse fiyat penceresini Dock'a küçültür. Kareler yalnızca bu Mac'in belleğinde kısa süre işlenir. Kaydedilmez, yüklenmez ve kimlik için kullanılmaz.",
    "id": "Memeriksa apakah ada orang kedua, dari wajah atau tubuh bagian atas, lalu meredam jendela harga ke Dock. Bingkai hanya diproses sebentar di memori Mac ini. Tidak disimpan, tidak diunggah, dan tidak dipakai untuk mengenali siapa pun.",
    "vi": "Kiểm tra có người thứ hai trong hình hay không, qua khuôn mặt hoặc phần thân trên, rồi thu cửa sổ giá vào Dock. Khung hình chỉ được xử lý trong chốc lát trong bộ nhớ của máy Mac này. Không lưu, không tải lên và không dùng để nhận diện ai.",
    "zh-Hans": "检测画面里是否出现第二个人（看到脸或上半身），出现时自动把行情窗口收起到 Dock。视频帧只在本机内存中转瞬处理，不保存、不上传、不做身份识别。",
    "zh-Hant": "檢查畫面裡是否出現第二個人（看到臉或上半身），出現時自動把行情視窗收起到 Dock。影片影格只在本機記憶體中短暫處理，不儲存、不上傳、不做身分識別。",
    "en-US": None,
    "en-GB": None,
}


def words_for():
    table: dict[str, dict[str, str]] = {lang: {} for lang in LANGS}
    for line in RAW.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) != 13:
            raise SystemExit("bad row %r (%s)" % (line, len(parts)))
        src, *vals = parts
        for lang, value in zip(LANGS, vals):
            if value:
                table[lang][src.lower()] = value
    return table


def long_copy(text):
    if not isinstance(text, str) or len(text) <= 12 or not LETTER.search(text):
        return False
    stripped = re.sub(r"\{[a-z_][a-z0-9_]*\}", "", text)
    return bool(LETTER.search(stripped))


def draft(lang, text, table):
    slots = []

    def hold(match):
        slots.append(match.group(0))
        return "\uE000%d\uE001" % (len(slots) - 1)

    protected = re.sub(r"\{[a-z_][a-z0-9_]*\}", hold, text)

    def repl(match):
        word = match.group(0)
        if word.lower() in KEEP:
            return word
        return table[lang].get(word.lower(), word)

    rendered = re.sub(r"[A-Za-z']+", repl, protected)
    for index, token in enumerate(slots):
        rendered = rendered.replace("\uE000%d\uE001" % index, token)
    return rendered


def strings_escape(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def main():
    table = words_for()
    root = ROOT / "resources" / "i18n"
    catalogs = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in root.glob("*.json")}
    english = catalogs["en-US"]["messages"]
    chinese = catalogs["zh-Hans"]["messages"]
    for lang, payload in catalogs.items():
        messages = payload["messages"]
        messages["app.display_name"] = "Skyrocket"
        if lang in ("en-US", "en-GB"):
            continue
        for key, value in list(messages.items()):
            if key == "privacy.camera_usage" and CAMERA.get(lang):
                messages[key] = CAMERA[lang]
                continue
            if lang == "zh-Hant" and value == chinese.get(key) and long_copy(value):
                converted = value.translate(S2T)
                if converted == value and key == "update.rollback_available":
                    converted = "可回復到{channel}版本 v{version}。"
                messages[key] = converted
                continue
            source = english.get(key, "")
            needs = value == source and long_copy(value)
            if lang == "ja" and re.search(r"[A-Za-z]{4,}", re.sub(r"\{[a-z_][a-z0-9_]*\}", "", value)):
                if any(word.lower() not in KEEP for word in re.findall(r"[A-Za-z]{4,}", value)):
                    needs = True
                    source = english.get(key, value)
            if needs and lang != "zh-Hant":
                messages[key] = draft(lang, source, table)
    # second pass: anything still identical gets reported, not silently stamped
    leftovers = []
    for lang, payload in catalogs.items():
        if lang in ("en-US", "en-GB"):
            continue
        for key, value in payload["messages"].items():
            if value == english.get(key) and long_copy(value):
                leftovers.append((lang, key, value[:80]))
            if lang == "zh-Hant" and value == chinese.get(key) and long_copy(value):
                leftovers.append(("zh-Hant=zh-Hans", key, value[:80]))
    if leftovers:
        print("LEFTOVER", len(leftovers))
        for item in leftovers[:40]:
            print(item[0], item[1], item[2])
        raise SystemExit(1)
    for lang, payload in catalogs.items():
        path = root / f"{lang}.json"
        raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        path.write_bytes(raw)
        camera = payload["messages"]["privacy.camera_usage"]
        folder = ROOT / "resources" / "macos" / f"{lang}.lproj"
        folder.mkdir(parents=True, exist_ok=True)
        body = "\n".join([
            '"CFBundleName" = "Skyrocket";',
            '"CFBundleDisplayName" = "Skyrocket";',
            '"NSCameraUsageDescription" = "%s";' % strings_escape(camera),
            "",
        ])
        (folder / "InfoPlist.strings").write_text(body, encoding="utf-8")
    print("rewrote drafts")


if __name__ == "__main__":
    main()
