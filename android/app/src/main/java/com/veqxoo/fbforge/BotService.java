// fbforge/android/app/src/main/java/com/veqxoo/fbforge/BotService.java
package com.veqxoo.fbforge;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;

public class BotService extends Service {

    private static final String CHANNEL = "fbforge-bot";
    private static final int NOTIFICATION_ID = 7;
    private PyObject bridge;

    @Override
    public void onCreate() {
        super.onCreate();
        bridge = Python.getInstance().getModule("bridge");
        bridge.callAttr("configure", getFilesDir().getAbsolutePath());
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        createChannel();
        Notification notification = buildNotification();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                    NOTIFICATION_ID,
                    notification,
                    Build.VERSION.SDK_INT >= 34
                            ? android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
                            : 0
            );
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
        String result = bridge.callAttr("start_bot").toString();
        return result.contains("already") ? START_STICKY : START_STICKY;
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationManager manager = getSystemService(NotificationManager.class);
        if (manager == null) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL, "fbforge bot", NotificationManager.IMPORTANCE_LOW
        );
        manager.createNotificationChannel(channel);
    }

    private Notification buildNotification() {
        Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                ? new Notification.Builder(this, CHANNEL)
                : new Notification.Builder(this);
        return builder
                .setContentTitle("fbforge")
                .setContentText("telegram bot is running")
                .setSmallIcon(R.drawable.ic_notify)
                .setOngoing(true)
                .build();
    }

    @Override
    public void onDestroy() {
        if (bridge != null) {
            bridge.callAttr("stop_bot");
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
