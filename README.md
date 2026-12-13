# windows-telnet-runner

Kumpulan tool untuk mengendalikan mesin Windows lewat **telnet** dari Termux.

Contoh target: `192.168.18.9` — host `KASIR-PC`, Windows 7, login `ITSUPPORT`.

## Isi

| File | Fungsi |
|------|--------|
| `rc.py` | Remote command runner. Login otomatis lewat telnet lalu jalankan satu perintah `cmd.exe`, output dibersihkan dan dikembalikan. |

## `rc.py`

### Cara pakai

```bash
python rc.py --host HOST --user USER --pw PW "perintah_windows"
```

Contoh:

```bash
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "hostname"
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "dir C:\\"
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "systeminfo"
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "query session"
```

> Credential **tidak** punya default di dalam kode. `--host`, `--user`, dan `--pw`
> wajib diisi lewat flag atau environment variable. Flag harus ditaruh **sebelum**
> perintah.

### Konfigurasi

Nilai bisa diubah lewat flag CLI atau environment variable. Urutan prioritas:
**flag CLI > env var > default**.

| Flag | Env | Default |
|------|-----|---------|
| `--host` | `TELNET_HOST` | *(wajib)* |
| `--user` | `TELNET_USER` | *(wajib)* |
| `--pw` | `TELNET_PW` | *(wajib)* |
| `--port` | `TELNET_PORT` | `23` |
| `--timeout` | `TELNET_TIMEOUT` | `30` (detik, tunggu output) |
| `--connect-timeout` | `TELNET_CONNECT_TIMEOUT` | `10` (detik) |
| `--encoding` | `TELNET_ENCODING` | `utf-8` (pakai `cp437`/`cp850` bila karakter rusak) |
| `--debug` | — | off (dump lalu lintas mentah ke stderr) |

Contoh pakai env:

```bash
export TELNET_HOST=10.0.0.5
export TELNET_USER=admin
export TELNET_PW=rahasia
python rc.py "ipconfig"
```

### Cara kerja singkat

1. Konek ke port telnet target, tangani negosiasi IAC (terima ECHO/SGA, tolak
   sisanya, escape `IAC IAC` dan subnegotiation `SB ... SE`).
2. Kirim username lalu tunggu prompt password, kirim password, lalu pastikan
   login berhasil (deteksi pesan gagal / munculnya prompt shell).
3. Jalankan `perintah & echo __END__<token>` sebagai penanda akhir output.
   Token acak agar tidak bentrok dengan output.
4. Ambil output sampai penanda, buang baris prompt/echo, cetak.

### Exit code

| Kode | Arti |
|------|------|
| `0` | sukses |
| `1` | gagal konek / login / penanda akhir tidak muncul (timeout) |
| `2` | argumen tidak lengkap |

## Prank / kirim pesan popup

`msg.exe` tersedia di target. Kirim popup ke session interaktif (lihat `query session`
untuk ID session, biasanya `Console`):

```bash
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "query session"
python rc.py --host 192.168.18.9 --user ITSUPPORT --pw rahasia "msg 2 /time:60 /v Teks pesan"
```

`/time:60` = popup tampil 60 detik lalu hilang otomatis.

## Catatan

- Telnet server target jalan di **Session 0 (Services)**. Proses GUI yang di-`start`
  dari sini **tidak** tampil di layar fisik. Untuk popup ke user gunakan `msg`.
- Hindari karakter `& | < > % ^` di teks pesan `msg` karena diinterpretasi `cmd.exe`.
- Telnet **tidak terenkripsi**. Jangan hardcode password di source; simpan di env var
  atau file `.env` yang tidak di-commit. Untuk keamanan lebih baik pertimbangkan
  SSH atau WinRM.
