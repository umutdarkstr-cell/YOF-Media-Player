
# ffplay ile MP4 Player - PySide6
# GEREKLİ: ffmpeg kurulu olmalı ve ffplay PATH'te olmalı
# Kurulum: https://ffmpeg.org/download.html  (Windows'ta ffmpeg/bin klasörünü PATH'e ekle)
# pip install PySide6

import sys, os, subprocess, json, time, signal
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                                QPushButton, QListWidget, QLabel, QSlider, QFileDialog, QComboBox)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

class FFplayPlayer(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("YOF Media Player - Your Own Film | YOF Labs")
        self.setGeometry(200, 80, 750, 560)
        self.setStyleSheet("""
            QMainWindow { background: #121212; }
            QLabel { color: white; }
            QListWidget { background: #1e1e1e; color: white; border: 1px solid #333; border-radius: 8px; font-size: 13px; }
            QListWidget::item:selected { background: #E50914; color: white; }
            QPushButton { background: #2a2a2a; color: white; border-radius: 18px; padding: 10px; font-weight: bold; }
            QPushButton:hover { background: #E50914; color: white; }
            QSlider::groove:horizontal { height: 6px; background: #333; border-radius: 3px; }
            QSlider::handle:horizontal { background: #E50914; width: 16px; border-radius: 8px; margin: -5px 0; }
            QComboBox { background: #2a2a2a; color: white; padding: 6px; border-radius: 8px; }
        """)

        self.playlist = []
        self.current_index = -1
        self.process = None
        self.is_paused = False
        self.duration = 0
        self.start_time = 0
        self.seek_offset = 0
        self.volume = 80

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Üst bilgi
        self.title_label = QLabel("🎬 Hiçbir video seçilmedi")
        self.title_label.setFont(QFont("Arial", 15, QFont.Bold))
        self.title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.title_label)

        self.info_label = QLabel("ffplay ayrı bir pencerede açılır - Bu pencere kumanda gibidir")
        self.info_label.setAlignment(Qt.AlignCenter)
        self.info_label.setStyleSheet("color: #aaa; font-size: 12px;")
        layout.addWidget(self.info_label)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.time_label)

        # İlerleme
        self.progress = QSlider(Qt.Horizontal)
        self.progress.setRange(0, 1000)
        self.progress.sliderReleased.connect(self.seek_to_slider)
        layout.addWidget(self.progress)

        # Playlist
        self.list_widget = QListWidget()
        self.list_widget.itemDoubleClicked.connect(self.play_selected)
        layout.addWidget(self.list_widget)

        # Kontroller
        btn_layout = QHBoxLayout()
        self.btn_open = QPushButton("📂 Video Ekle")
        self.btn_open.clicked.connect(self.add_files)
        self.btn_prev = QPushButton("⏮")
        self.btn_prev.clicked.connect(self.prev_video)
        self.btn_play = QPushButton("▶ Oynat")
        self.btn_play.clicked.connect(self.toggle_play)
        self.btn_stop = QPushButton("⏹ Durdur")
        self.btn_stop.clicked.connect(self.stop_video)
        self.btn_next = QPushButton("⏭")
        self.btn_next.clicked.connect(self.next_video)
        self.btn_clear = QPushButton("🗑 Temizle")
        self.btn_clear.clicked.connect(self.clear_playlist)
        for b in [self.btn_open, self.btn_prev, self.btn_play, self.btn_stop, self.btn_next, self.btn_clear]:
            btn_layout.addWidget(b)
        layout.addLayout(btn_layout)

        # Alt bar: Ses + Hız + Kalite
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel("🔊 Ses:"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(80)
        self.vol_slider.valueChanged.connect(self.change_volume)
        bottom.addWidget(self.vol_slider)

        bottom.addWidget(QLabel("Hız:"))
        self.speed_box = QComboBox()
        self.speed_box.addItems(["0.5x", "1.0x", "1.25x", "1.5x", "2.0x"])
        self.speed_box.setCurrentText("1.0x")
        bottom.addWidget(self.speed_box)

        self.btn_full = QPushButton("⛶ Tam Ekran")
        self.btn_full.clicked.connect(self.toggle_fullscreen_ffplay)
        bottom.addWidget(self.btn_full)

        layout.addLayout(bottom)

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_progress)
        self.timer.start(500)

        self.check_timer = QTimer()
        self.check_timer.timeout.connect(self.check_finished)
        self.check_timer.start(1000)

    # ---------- FFPROBE ile süre alma ----------
    def get_duration(self, path):
        try:
            r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                                "-show_format", path], capture_output=True, text=True, timeout=5)
            data = json.loads(r.stdout)
            return int(float(data["format"]["duration"]))
        except:
            return 0

    def fmt(self, s):
        return f"{s//60:02d}:{s%60:02d}"

    # ---------- Dosya ----------
    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Video Seç", "", "Video (*.mp4 *.mkv *.avi *.mov *.webm *.flv);;All Files (*)")
        for f in files:
            if f not in self.playlist:
                self.playlist.append(f)
                self.list_widget.addItem(os.path.basename(f))
        if self.current_index == -1 and self.playlist:
            self.current_index = 0
            self.list_widget.setCurrentRow(0)

    # ---------- Oynatma Motoru ----------
    def start_ffplay(self, path, ss=0):
        self.kill_ffplay()
        speed = self.speed_box.currentText().replace("x", "")
        # ffplay argümanları
        cmd = [
            "ffplay",
            "-autoexit",          # video bitince kapan
            "-exitonkeydown",     # tuşa basınca kapan
            "-exitonmousedown",
            "-volume", str(self.volume),
            "-ss", str(ss),       # kaldığı yerden başlat
            "-vf", f"setpts={1/float(speed)}*PTS",
            "-af", f"atempo={speed}",
            "-window_title", f"YOF Media Player - {os.path.basename(path)}",
            "-x", "960", "-y", "540",
            path
        ]
        try:
            # Windows'ta console penceresi açılmasın
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            self.process = subprocess.Popen(cmd, **kwargs)
            self.start_time = time.time()
            self.seek_offset = ss
            self.is_paused = False
            self.btn_play.setText("⏸ Duraklat")
        except FileNotFoundError:
            self.title_label.setText("❌ ffplay bulunamadı! ffmpeg kurulu mu? PATH'e ekledin mi?")
        except Exception as e:
            self.title_label.setText(f"Hata: {e}")

    def kill_ffplay(self):
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
                self.process.wait(timeout=2)
            except:
                try: self.process.kill()
                except: pass
        self.process = None

    def play_at(self, index):
        if not self.playlist or index < 0 or index >= len(self.playlist):
            return
        self.current_index = index
        path = self.playlist[index]
        self.duration = self.get_duration(path)
        self.title_label.setText(f"🎬 {os.path.basename(path)}")
        self.list_widget.setCurrentRow(index)
        self.progress.setValue(0)
        self.start_ffplay(path, ss=0)

    def play_selected(self, item):
        self.play_at(self.list_widget.row(item))

    def current_pos(self):
        if not self.process or self.is_paused:
            return self.seek_offset + (self._paused_elapsed if hasattr(self, '_paused_elapsed') else 0)
        return self.seek_offset + int(time.time() - self.start_time)

    def toggle_play(self):
        if self.current_index == -1:
            if self.playlist:
                self.play_at(0)
            return
        if not self.process or self.process.poll() is not None:
            # durmuşsa baştan veya kaldığı yerden
            pos = int((self.progress.value()/1000)*self.duration) if self.duration else 0
            self.start_ffplay(self.playlist[self.current_index], ss=pos)
            return
        # Pause / Resume - process'i dondur
        try:
            if not self.is_paused:
                # Duraklat
                if sys.platform == "win32":
                    # Windows: suspend için psutil yoksa terminate yerine durduramıyoruz, o yüzden seek ile devam edeceğiz
                    # En basit yöntem: pozisyonu kaydet, kapat
                    self._paused_elapsed = int(time.time() - self.start_time)
                    self.kill_ffplay()
                else:
                    self.process.send_signal(signal.SIGSTOP)
                    self._paused_elapsed = int(time.time() - self.start_time)
                self.is_paused = True
                self.btn_play.setText("▶ Devam Et")
            else:
                # Devam et
                if sys.platform == "win32":
                    pos = self.seek_offset + getattr(self, '_paused_elapsed', 0)
                    self.start_ffplay(self.playlist[self.current_index], ss=pos)
                else:
                    self.process.send_signal(signal.SIGCONT)
                    self.start_time = time.time() - self._paused_elapsed
                self.is_paused = False
                self.btn_play.setText("⏸ Duraklat")
        except Exception as e:
            print(e)

    def stop_video(self):
        self.kill_ffplay()
        self.is_paused = False
        self.btn_play.setText("▶ Oynat")
        self.progress.setValue(0)
        self.time_label.setText("00:00 / 00:00")

    def next_video(self):
        if self.playlist:
            self.play_at((self.current_index + 1) % len(self.playlist))

    def prev_video(self):
        if self.playlist:
            self.play_at((self.current_index - 1) % len(self.playlist))

    def clear_playlist(self):
        self.stop_video()
        self.playlist.clear()
        self.list_widget.clear()
        self.current_index = -1
        self.title_label.setText("🎬 Hiçbir video seçilmedi")

    def seek_to_slider(self):
        if self.current_index == -1 or self.duration == 0:
            return
        pos = int((self.progress.value()/1000)*self.duration)
        # ffplay'de seek = yeniden başlat
        self.start_ffplay(self.playlist[self.current_index], ss=pos)

    def change_volume(self, v):
        self.volume = v
        # ffplay çalışırken ses değişimi için yeniden başlatmak gerekir, o yüzden sadece yeni videoda geçerli
        # Ama anlık olsun istersen: videoyu kaldığı yerden yeniden başlat
        if self.process and self.process.poll() is None and not self.is_paused:
            pos = self.current_pos()
            self.start_ffplay(self.playlist[self.current_index], ss=pos)

    def toggle_fullscreen_ffplay(self):
        # ffplay'de 'f' tuşu tam ekran yapar, ama ayrı pencerede olduğu için kullanıcıya bilgi ver
        self.info_label.setText("💡 ffplay penceresine tıkla ve 'f' tuşuna bas = Tam Ekran | 'q' = Kapat | Space = Duraklat")

    def update_progress(self):
        if self.process and self.process.poll() is None and not self.is_paused and self.duration > 0:
            pos = self.seek_offset + int(time.time() - self.start_time)
            if pos <= self.duration:
                self.progress.setValue(int((pos/self.duration)*1000))
                self.time_label.setText(f"{self.fmt(pos)} / {self.fmt(self.duration)}")

    def check_finished(self):
        if self.process and self.process.poll() is not None and not self.is_paused and self.current_index != -1:
            # video bittiyse (autoexit ile kapandıysa)
            if self.progress.value() >= 950 or self.duration == 0:
                # kullanıcı manuel kapatmadıysa sonrakine geç
                # küçük bekleme: eğer stop'a basılmadıysa
                pass

    def closeEvent(self, event):
        self.kill_ffplay()
        event.accept()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = FFplayPlayer()
    win.show()
    sys.exit(app.exec())
