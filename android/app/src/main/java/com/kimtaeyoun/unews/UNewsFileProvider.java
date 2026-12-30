package com.kimtaeyoun.unews;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.FileNotFoundException;
import java.util.List;

/**
 * 파일 하나를 다른 앱에 안전하게 넘기기 위한 최소 ContentProvider.
 * AndroidX FileProvider 대신 프레임워크만으로 같은 역할을 한다.
 *  - updates/<파일>.apk  : 앱이 내려받은 업데이트 APK (캐시 폴더)
 *  - backup/<파일>.json  : 내보낸 백업 파일 (앱 전용 외부 저장소)
 */
public class UNewsFileProvider extends ContentProvider {

    public static final String AUTHORITY = "com.kimtaeyoun.unews.files";
    public static final String DIR_UPDATES = "updates";
    public static final String DIR_BACKUP = "backup";

    public static File updatesDir(Context ctx) {
        File d = new File(ctx.getCacheDir(), DIR_UPDATES);
        if (!d.exists()) d.mkdirs();
        return d;
    }

    public static File backupDir(Context ctx) {
        File base = ctx.getExternalFilesDir(null);
        if (base == null) base = ctx.getFilesDir();
        File d = new File(base, DIR_BACKUP);
        if (!d.exists()) d.mkdirs();
        return d;
    }

    public static Uri uriFor(File f) {
        File parent = f.getParentFile();
        String dir = (parent != null && DIR_BACKUP.equals(parent.getName())) ? DIR_BACKUP : DIR_UPDATES;
        return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(dir).appendPath(f.getName()).build();
    }

    private File resolve(Uri uri) {
        List<String> seg = uri.getPathSegments();
        if (seg == null || seg.size() != 2) return null;
        String name = seg.get(1);
        if (name == null || name.contains("/") || name.contains("..")) return null;
        if (DIR_UPDATES.equals(seg.get(0))) return new File(updatesDir(getContext()), name);
        if (DIR_BACKUP.equals(seg.get(0))) return new File(backupDir(getContext()), name);
        return null;
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        String n = uri.getLastPathSegment();
        if (n == null) return "application/octet-stream";
        if (n.endsWith(".apk")) return "application/vnd.android.package-archive";
        if (n.endsWith(".json")) return "application/json";
        return "application/octet-stream";
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File f = resolve(uri);
        if (f == null || !f.exists()) throw new FileNotFoundException(String.valueOf(uri));
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        return null;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        throw new UnsupportedOperationException("read-only provider");
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only provider");
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        throw new UnsupportedOperationException("read-only provider");
    }
}
