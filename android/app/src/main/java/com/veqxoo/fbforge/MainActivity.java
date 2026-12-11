// fbforge/android/app/src/main/java/com/veqxoo/fbforge/MainActivity.java
package com.veqxoo.fbforge;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

import org.json.JSONObject;

import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {

    private PyObject bridge;
    private TextView status;
    private TextView console;
    private TextView toolOutput;
    private EditText tokenInput;
    private EditText passwordInput;
    private EditText totpInput;
    private EditText mergeInput;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final StringBuilder consoleBuffer = new StringBuilder();

    private final Runnable logPoller = new Runnable() {
        @Override
        public void run() {
            try {
                String fresh = bridge.callAttr("logs").toString();
                if (!fresh.isEmpty()) {
                    consoleBuffer.append(fresh).append('\n');
                    String[] lines = consoleBuffer.toString().split("\n");
                    int keep = Math.min(lines.length, 120);
                    StringBuilder trimmed = new StringBuilder();
                    for (int i = lines.length - keep; i < lines.length; i++) {
                        trimmed.append(lines[i]).append('\n');
                    }
                    consoleBuffer.setLength(0);
                    consoleBuffer.append(trimmed);
                    console.setText(consoleBuffer.toString());
                }
            } catch (Exception ignored) {
            }
            handler.postDelayed(this, 1500);
        }
    };

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.activity_main);

        status = findViewById(R.id.status);
        console = findViewById(R.id.console);
        toolOutput = findViewById(R.id.toolOutput);
        tokenInput = findViewById(R.id.tokenInput);
        passwordInput = findViewById(R.id.passwordInput);
        totpInput = findViewById(R.id.totpInput);
        mergeInput = findViewById(R.id.mergeInput);

        bridge = Python.getInstance().getModule("bridge");
        bridge.callAttr("configure", getFilesDir().getAbsolutePath());

        loadConfig();

        findViewById(R.id.startBot).setOnClickListener(v -> startBot());
        findViewById(R.id.stopBot).setOnClickListener(v -> stopBot());
        findViewById(R.id.saveConfig).setOnClickListener(v -> saveConfig());
        findViewById(R.id.totpButton).setOnClickListener(v ->
                toolOutput.setText(bridge.callAttr("totp", totpInput.getText().toString().trim()).toString()));
        findViewById(R.id.accountsButton).setOnClickListener(v ->
                toolOutput.setText(bridge.callAttr("accounts", 8).toString()));
        findViewById(R.id.exportButton).setOnClickListener(v -> shareWorkbook());
        findViewById(R.id.backfillButton).setOnClickListener(v -> runBackground("backfill"));
        findViewById(R.id.mergeButton).setOnClickListener(v -> runBackground("merge"));

        handler.post(logPoller);
        refreshStatus();
    }

    private void loadConfig() {
        try {
            JSONObject cfg = new JSONObject(bridge.callAttr("get_config").toString());
            JSONObject telegram = cfg.optJSONObject("telegram");
            if (telegram != null) {
                tokenInput.setText(telegram.optString("token", ""));
                passwordInput.setText(telegram.optString("password", ""));
            }
        } catch (Exception exc) {
            toolOutput.setText("config error: " + exc);
        }
    }

    private void saveConfig() {
        String result = bridge.callAttr(
                "save_config",
                tokenInput.getText().toString().trim(),
                passwordInput.getText().toString()
        ).toString();
        toolOutput.setText(result);
    }

    private void startBot() {
        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 1);
        }
        Intent intent = new Intent(this, BotService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(intent);
        } else {
            startService(intent);
        }
        status.setText("bot starting");
    }

    private void stopBot() {
        stopService(new Intent(this, BotService.class));
        status.setText("bot stopped");
    }

    private void refreshStatus() {
        try {
            boolean running = Boolean.parseBoolean(bridge.callAttr("bot_running").toString());
            status.setText(running ? "bot running" : "bot stopped");
        } catch (Exception exc) {
            status.setText("status error: " + exc.getMessage());
        }
    }

    private void runBackground(String action) {
        toolOutput.setText("working: " + action);
        worker.execute(() -> {
            String result;
            try {
                if (action.equals("backfill")) {
                    result = bridge.callAttr("backfill").toString();
                } else {
                    result = bridge.callAttr("merge", mergeInput.getText().toString()).toString();
                }
            } catch (Exception exc) {
                result = "error: " + exc;
            }
            final String output = result;
            handler.post(() -> toolOutput.setText(output));
        });
    }

    private void shareWorkbook() {
        try {
            String path = bridge.callAttr("export_xlsx").toString();
            File file = new File(path);
            if (!file.exists()) {
                toolOutput.setText("no workbook yet: " + path);
                return;
            }
            Uri uri = ShareProvider.uriFor(this, file);
            Intent intent = new Intent(Intent.ACTION_SEND);
            intent.setType("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
            intent.putExtra(Intent.EXTRA_STREAM, uri);
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            startActivity(Intent.createChooser(intent, "export accounts.xlsx"));
        } catch (Exception exc) {
            toolOutput.setText("export error: " + exc);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
    }

    @Override
    protected void onDestroy() {
        handler.removeCallbacks(logPoller);
        worker.shutdownNow();
        super.onDestroy();
    }
}
