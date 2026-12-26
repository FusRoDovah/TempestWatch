package com.fusrodovah.tempesttrack;

import android.annotation.SuppressLint;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import java.util.Arrays;
import java.util.Locale;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** What the Python side (tempest_android.py) may ask of the phone. Lives as long as the process, unlike the activity. */
@SuppressLint("StaticFieldLeak")
public final class Host {
    private static final String KEY = "tempesttrack";
    static Context app;
    static volatile MainActivity activity;
    private static String address;

    private Host() { }

    /** Starts the program (once per process) and returns the address of its page. Slow the first time. */
    static synchronized String start() {
        if (address == null) {
            if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
            String name = Build.MODEL.startsWith(Build.MANUFACTURER) ? Build.MODEL : Build.MANUFACTURER + " " + Build.MODEL;
            address = module().callAttr("start", app.getFilesDir().getPath(), name.substring(0, 1).toUpperCase(Locale.ROOT) + name.substring(1)).toString();
        }
        return address;
    }

    static PyObject module() {
        return Python.getInstance().getModule("tempest_android");
    }

    // Called from Python, on its threads

    public static void tell(String script) {
        MainActivity now = activity;
        if (now != null) now.tell(script);
    }

    /** A message about a release. page: what a touch opens, such as "#/title/…". Returns false if the user does not want any. */
    public static boolean notify(String title, String text, String page) {
        NotificationManager manager = app.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel("releases", "New releases", NotificationManager.IMPORTANCE_DEFAULT));
        if (!manager.areNotificationsEnabled()) return false;
        Intent open = new Intent(app, MainActivity.class).putExtra("page", page).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        int number = title.hashCode();
        manager.notify("release", number, new Notification.Builder(app, "releases")
                .setSmallIcon(R.drawable.ic_note).setColor(0xFF00A3B8).setContentTitle(title).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text)).setAutoCancel(true)
                .setContentIntent(PendingIntent.getActivity(app, number, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).build());
        return true;
    }

    /** Asks where a new file should go; its address, or null. */
    public static String chooseTarget(String name, String type) {
        MainActivity now = activity;
        return now == null ? null : now.files.chooseTarget(name, type);
    }

    public static void deliver(String file, String target) throws IOException {
        try (InputStream in = new FileInputStream(file); OutputStream out = app.getContentResolver().openOutputStream(Uri.parse(target), "wt")) {
            if (out == null) throw new IOException("The place cannot be written to");
            Files.copy(in, out);
        }
    }

    public static boolean openUrl(String url) {
        try {
            app.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addCategory(Intent.CATEGORY_BROWSABLE).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return true;
        } catch (android.content.ActivityNotFoundException none) {
            return false;
        }
    }

    public static void screen(String background) {
        MainActivity now = activity;
        if (now != null) now.runOnUiThread(() -> now.screen(background));
    }

    /** text: what is going on, or null when nothing needs the phone awake any more. */
    public static void keepAlive(String text) {
        Intent service = new Intent(app, KeepAlive.class).putExtra("text", text);
        try {
            if (text == null) app.stopService(service); else app.startForegroundService(service);
        } catch (IllegalStateException refused) { // only allowed while the app is in front
            Log.w("TempestTrack", "Background work is not allowed now", refused);
        }
    }

    // The key never leaves the phone's Keystore. Sealed data: 12 bytes IV, then the text with its tag.

    private static SecretKey key() throws GeneralSecurityException, IOException {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.getKey(KEY, null) instanceof SecretKey found) return found;
        KeyGenerator maker = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        maker.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
        return maker.generateKey();
    }

    public static byte[] seal(byte[] data) throws GeneralSecurityException, IOException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] text = cipher.doFinal(data);
        byte[] all = Arrays.copyOf(cipher.getIV(), 12 + text.length);
        System.arraycopy(text, 0, all, 12, text.length);
        return all;
    }

    public static byte[] unseal(byte[] all) throws GeneralSecurityException, IOException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, all, 0, 12));
        return cipher.doFinal(all, 12, all.length - 12);
    }
}
