package com.familycalendar.converter;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.provider.CalendarContract.Calendars;
import android.provider.CalendarContract.Events;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayDeque;
import java.util.HashMap;

/** Shows the app's own pages and connects them to the phone's files and calendar. */
public class MainActivity extends Activity {
    private static final String HOST = "appassets.androidplatform.net";
    private static final int PICK_FILE = 1;
    private static final int SAVE_FILE = 2;
    private static final int CALENDAR_PERMISSION = 3;

    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    /** Files waiting to be saved, one save dialog at a time: {name, mime, text}. */
    private final ArrayDeque<String[]> saveQueue = new ArrayDeque<>();
    private String[] saving;
    private int savedCount;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);

        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);

        web.addJavascriptInterface(new Bridge(), "Android");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return asset(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !HOST.equals(request.getUrl().getHost());
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType("*/*");
                intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,
                        params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
                startActivityForResult(intent, PICK_FILE);
                return true;
            }
        });
        web.loadUrl("https://" + HOST + "/index.html");
    }

    /** Serves files packed in the APK; everything else is refused, so nothing leaves the phone. */
    private WebResourceResponse asset(Uri url) {
        String path = url.getPath() == null ? "" : url.getPath().replaceFirst("^/", "");
        // Only web requests are filtered; file pickers and in-memory data work as usual.
        if (!"https".equals(url.getScheme()) && !"http".equals(url.getScheme())) return null;
        if (HOST.equals(url.getHost())) {
            try {
                return new WebResourceResponse(mime(path), null, getAssets().open(path));
            } catch (IOException missing) {
                // fall through to "not found"
            }
        }
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not found",
                new HashMap<>(), new ByteArrayInputStream(new byte[0]));
    }

    private static String mime(String path) {
        if (path.endsWith(".html")) return "text/html";
        if (path.endsWith(".js") || path.endsWith(".mjs")) return "text/javascript";
        if (path.endsWith(".css")) return "text/css";
        if (path.endsWith(".json")) return "application/json";
        if (path.endsWith(".wasm")) return "application/wasm";
        if (path.endsWith(".jpg")) return "image/jpeg";
        return "application/octet-stream";
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        Uri uri = result == RESULT_OK && data != null ? data.getData() : null;
        if (request == PICK_FILE && fileCallback != null) {
            ClipData clip = result == RESULT_OK && data != null ? data.getClipData() : null;
            Uri[] chosen = null;
            if (clip != null && clip.getItemCount() > 0) {
                chosen = new Uri[clip.getItemCount()];
                for (int i = 0; i < chosen.length; i++) chosen[i] = clip.getItemAt(i).getUri();
            } else if (uri != null) {
                chosen = new Uri[] {uri};
            }
            fileCallback.onReceiveValue(chosen);
            fileCallback = null;
        } else if (request == SAVE_FILE && saving != null) {
            if (uri != null) {
                try (OutputStream out = getContentResolver().openOutputStream(uri)) {
                    out.write(saving[2].getBytes(StandardCharsets.UTF_8));
                    savedCount++;
                } catch (IOException error) {
                    message("\"" + saving[0] + "\" could not be saved: " + error.getMessage());
                }
            }
            saving = null;
            saveNext();
        }
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        if (request != CALENDAR_PERMISSION) return;
        if (hasCalendarPermission()) sendCalendars();
        else message("Calendar permission was not granted. You can still use \"Save .ics\".");
    }

    /** Opens the save dialog for the next queued file; reports when the queue is empty. */
    private void saveNext() {
        saving = saveQueue.poll();
        if (saving == null) {
            if (savedCount > 0) message(savedCount == 1 ? "File saved." : savedCount + " files saved.");
            return;
        }
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(saving[1]);
        intent.putExtra(Intent.EXTRA_TITLE, saving[0]);
        startActivityForResult(intent, SAVE_FILE);
    }

    private boolean hasCalendarPermission() {
        return checkSelfPermission(Manifest.permission.READ_CALENDAR) == PackageManager.PERMISSION_GRANTED
                && checkSelfPermission(Manifest.permission.WRITE_CALENDAR) == PackageManager.PERMISSION_GRANTED;
    }

    private void script(String code) {
        runOnUiThread(() -> web.evaluateJavascript(code, null));
    }

    private void message(String text) {
        script("window.onMessage(" + JSONObject.quote(text) + ")");
    }

    private void sendCalendars() {
        JSONArray list = new JSONArray();
        String[] columns = {Calendars._ID, Calendars.CALENDAR_DISPLAY_NAME, Calendars.ACCOUNT_NAME};
        String writable = Calendars.CALENDAR_ACCESS_LEVEL + " >= " + Calendars.CAL_ACCESS_CONTRIBUTOR;
        try (Cursor cursor = getContentResolver().query(Calendars.CONTENT_URI, columns, writable, null, null)) {
            while (cursor != null && cursor.moveToNext()) {
                list.put(new JSONObject()
                        .put("id", cursor.getLong(0))
                        .put("name", cursor.getString(1))
                        .put("account", cursor.getString(2)));
            }
        } catch (JSONException error) {
            message("The calendars could not be listed.");
            return;
        }
        script("window.onCalendars(" + list + ")");
    }

    /** Adds events, skipping any with the same title and start already in that calendar. */
    private String insert(long calendar, JSONArray events) throws JSONException {
        int added = 0;
        int skipped = 0;
        for (int i = 0; i < events.length(); i++) {
            JSONObject event = events.getJSONObject(i);
            boolean allDay = event.getString("start").isEmpty();
            String zoneName = event.optString("zone");
            ZoneId zone = allDay ? ZoneOffset.UTC
                    : zoneName.isEmpty() ? ZoneId.systemDefault() : ZoneId.of(zoneName);
            long begin = millis(event.getString("date"), event.getString("start"), zone);
            long end = millis(event.getString("endDate"), event.getString("end"), zone);
            String title = event.getString("title");

            String where = Events.CALENDAR_ID + "=? AND " + Events.TITLE + "=? AND "
                    + Events.DTSTART + "=? AND " + "deleted=0";
            String[] values = {String.valueOf(calendar), title, String.valueOf(begin)};
            try (Cursor found = getContentResolver().query(
                    Events.CONTENT_URI, new String[] {Events._ID}, where, values, null)) {
                if (found != null && found.getCount() > 0) {
                    skipped++;
                    continue;
                }
            }

            ContentValues row = new ContentValues();
            row.put(Events.CALENDAR_ID, calendar);
            row.put(Events.TITLE, title);
            row.put(Events.DTSTART, begin);
            String rule = event.optString("rrule").replaceFirst("^RRULE:", "");
            if (rule.isEmpty()) {
                row.put(Events.DTEND, end);
            } else {
                // Android wants a length, not an end time, for repeating events.
                row.put("rrule", rule);
                row.put("duration", allDay ? "P" + (end - begin) / 86400000L + "D" : "PT" + (end - begin) / 1000L + "S");
            }
            row.put("eventLocation", event.optString("location"));
            row.put("description", event.optString("description"));
            row.put(Events.ALL_DAY, allDay ? 1 : 0);
            row.put(Events.EVENT_TIMEZONE, allDay ? "UTC" : zone.getId());
            if (getContentResolver().insert(Events.CONTENT_URI, row) != null) added++;
        }
        return "Added " + added + " events." + (skipped > 0 ? " " + skipped + " were already there." : "");
    }

    private static long millis(String date, String time, ZoneId zone) {
        LocalDate day = LocalDate.parse(date);
        LocalDateTime moment = time.isEmpty() ? day.atStartOfDay()
                : LocalDateTime.parse(date + "T" + time);
        return moment.atZone(zone).toInstant().toEpochMilli();
    }

    private class Bridge {
        @JavascriptInterface
        public void keepAwake(boolean on) {
            runOnUiThread(() -> {
                if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            });
        }

        @JavascriptInterface
        public void saveFile(String name, String text) {
            try {  // Map.of would need Android 11; this works back to Android 8
                JSONObject file = new JSONObject().put("name", name).put("mime", "text/calendar").put("text", text);
                saveFiles(new JSONArray().put(file).toString());
            } catch (JSONException error) {
                message("The file could not be prepared: " + error.getMessage());
            }
        }

        /** Saves several files, asking where to put each: [{name, mime, text}, ...]. */
        @JavascriptInterface
        public void saveFiles(String json) {
            runOnUiThread(() -> {
                try {
                    JSONArray files = new JSONArray(json);
                    for (int i = 0; i < files.length(); i++) {
                        JSONObject file = files.getJSONObject(i);
                        saveQueue.add(new String[] {
                                file.getString("name"), file.optString("mime", "text/plain"), file.getString("text")});
                    }
                } catch (JSONException error) {
                    message("The files could not be prepared: " + error.getMessage());
                    return;
                }
                if (saving == null) {
                    savedCount = 0;
                    saveNext();
                }
            });
        }

        @JavascriptInterface
        public void listCalendars() {
            runOnUiThread(() -> {
                if (hasCalendarPermission()) {
                    sendCalendars();
                } else {
                    requestPermissions(new String[] {
                            Manifest.permission.READ_CALENDAR, Manifest.permission.WRITE_CALENDAR
                    }, CALENDAR_PERMISSION);
                }
            });
        }

        @JavascriptInterface
        public void addEvents(String calendarId, String json) {
            new Thread(() -> {
                try {
                    message(insert(Long.parseLong(calendarId), new JSONArray(json)));
                } catch (Exception error) {
                    message("Events could not be added: " + error.getMessage());
                }
            }).start();
        }
    }
}
