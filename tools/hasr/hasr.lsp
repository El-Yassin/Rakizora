;;; hasr.lsp — حصر مساحات الحوائط داخل AutoCAD (نفس منطق tools/hasr/hasr.py)
;;; تحميل: APPLOAD ← اختر hasr.lsp (أو أضفه إلى Startup Suite).
;;; الأوامر:
;;;   HASR       واجهة: اختر خطوط الحدود المغلقة ثم الفتحات (خطوط مغلقة أو هاتشات شبابيك).
;;;              يرسم هاتشاً صافياً على الطبقة QTY-AREA مساحته = الإجمالي - الفتحات.
;;;   HASRPLAN   مسقط (مسجد / سور ...): اختر الخط المغلق، أدخل الارتفاع وعدد الأوجه وطول البوابات،
;;;              يرسم مفرود الحوائط مهشّراً بمساحة = (المحيط - البوابات) × الارتفاع × الأوجه.
;;;   HASRTABLE  يضع جدول AutoCAD أصلياً بكل البنود والإجمالي.
;;;   HASRCSV    يحفظ البنود في ملف CSV (يفتح في Excel).
;;;   HASRSUM    يجمع مساحات هاتشات الطبقة QTY-AREA للتحقق.
;;;   HASRRESET  يمسح البنود المسجلة (لا يمسح الرسم).
;;; ملاحظة: لم يُجرَّب هذا الملف داخل AutoCAD عند كتابته — جرّبه أولاً على نسخة من الرسمة.

(vl-load-com)
(setq *hasr-rows* (if *hasr-rows* *hasr-rows* nil)) ; ((element item count L H faces signed-area) ...)

(defun hasr:doc () (vla-get-ActiveDocument (vlax-get-acad-object)))
(defun hasr:ms () (vla-get-ModelSpace (hasr:doc)))
(defun hasr:layer (name color)
  (if (not (tblsearch "LAYER" name))
    (entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord")
                   (cons 2 name) '(70 . 0) (cons 62 color)))))
(defun hasr:r2 (x) (rtos x 2 2))
(defun hasr:add (el item n L H faces area)
  (setq *hasr-rows* (append *hasr-rows* (list (list el item n L H faces area)))))

;; bounding box of an object -> (xmin ymin xmax ymax)
(defun hasr:bb (obj / mn mx)
  (vla-GetBoundingBox obj 'mn 'mx)
  (setq mn (vlax-safearray->list mn) mx (vlax-safearray->list mx))
  (list (car mn) (cadr mn) (car mx) (cadr mx)))

;; closed LWPOLYLINE that is an axis-aligned rectangle -> (w h), else nil
(defun hasr:rect (obj / bb w h)
  (setq bb (hasr:bb obj) w (- (caddr bb) (car bb)) h (- (cadddr bb) (cadr bb)))
  (if (equal (* w h) (vla-get-Area obj) 1e-6) (list w h)))

;; temporary rectangle polyline around a window hatch, used as an inner loop
(defun hasr:boxpoly (bb / pts arr pl)
  (setq pts (list (car bb) (cadr bb) (caddr bb) (cadr bb) (caddr bb) (cadddr bb) (car bb) (cadddr bb)))
  (setq arr (vlax-make-safearray vlax-vbDouble (cons 0 7)))
  (vlax-safearray-fill arr pts)
  (setq pl (vla-AddLightWeightPolyline (hasr:ms) arr))
  (vla-put-Closed pl :vlax-true)
  (vla-put-Layer pl "QTY-AREA")
  pl)

(defun hasr:loop (obj / arr)
  (setq arr (vlax-make-safearray vlax-vbObject (cons 0 0)))
  (vlax-safearray-put-element arr 0 obj)
  arr)

(defun hasr:newhatch (/ h)
  (setq h (vla-AddHatch (hasr:ms) acHatchPatternTypePreDefined "ANSI31" :vlax-false))
  (vla-put-Layer h "QTY-AREA")
  (vla-put-PatternScale h (if *hasr-scale* *hasr-scale* 0.1))
  (vla-put-HatchStyle h acHatchStyleNormal)
  h)

(defun hasr:label (txt pt hgt / m)
  (setq m (vla-AddMText (hasr:ms) (vlax-3d-point pt) 0.0
                        (strcat "{\\fArial|b0|i0|c178|p34;" txt "}")))
  (vla-put-Height m hgt)
  (vla-put-AttachmentPoint m acAttachmentPointMiddleCenter)
  (vla-put-InsertionPoint m (vlax-3d-point pt))
  (vla-put-Layer m "QTY-NOTES")
  m)

;;; ------------------------------------------------------------------ HASR
(defun c:HASR (/ el ss ssO i obj outs opens gross ded h bb rd n key grp lst tmp net bbs hgt)
  (hasr:layer "QTY-AREA" 30) (hasr:layer "QTY-NOTES" 5)
  (setq el (getstring T "\nاسم العنصر (مثال: الواجهة 1): "))
  (if (= el "") (setq el (strcat "واجهة " (itoa (1+ (length (hasr:elements)))))))
  (prompt "\nاختر خطوط حدود الواجهة المغلقة (جزء أو أكثر): ")
  (setq ss (ssget '((0 . "LWPOLYLINE"))))
  (if (not ss) (progn (prompt "\nلم يُختر شيء.") (exit)))
  (setq outs nil gross 0.0 i 0)
  (repeat (sslength ss)
    (setq obj (vlax-ename->vla-object (ssname ss i)) i (1+ i))
    (if (= (vla-get-Closed obj) :vlax-true)
      (progn
        (setq outs (cons obj outs) gross (+ gross (vla-get-Area obj)) rd (hasr:rect obj))
        (if rd (hasr:add el "حدود" 1 (car rd) (cadr rd) 1 (vla-get-Area obj))
               (hasr:add el "حدود (شكل غير مستطيل)" 1 nil nil 1 (vla-get-Area obj))))
      (prompt "\nتجاهلت خطاً غير مغلق.")))
  (prompt "\nاختر الفتحات (خطوط مغلقة أو هاتشات الشبابيك) أو Enter إذا لا توجد: ")
  (setq ssO (ssget '((-4 . "<OR") (0 . "LWPOLYLINE") (0 . "HATCH") (-4 . "OR>"))))
  (setq opens nil grp nil ded 0.0 tmp nil i 0)
  (if ssO
    (repeat (sslength ssO)
      (setq obj (vlax-ename->vla-object (ssname ssO i)) i (1+ i))
      (if (= (vla-get-ObjectName obj) "AcDbHatch")
        (setq bb (hasr:bb obj) obj (hasr:boxpoly bb) tmp (cons obj tmp)))
      (if (= (vla-get-Closed obj) :vlax-true)
        (progn
          (setq opens (cons obj opens) ded (+ ded (vla-get-Area obj)) rd (hasr:rect obj))
          (setq key (if rd (strcat (hasr:r2 (car rd)) "x" (hasr:r2 (cadr rd))) (hasr:r2 (vla-get-Area obj))))
          (if (assoc key grp)
            (setq grp (subst (list key (1+ (cadr (assoc key grp))) rd (+ (cadddr (assoc key grp)) (vla-get-Area obj)))
                             (assoc key grp) grp))
            (setq grp (cons (list key 1 rd (vla-get-Area obj)) grp)))))))
  (foreach g (reverse grp)
    (setq rd (caddr g))
    (hasr:add el "خصم فتحة" (cadr g) (if rd (car rd)) (if rd (cadr rd)) 1 (- (cadddr g))))
  ;; net hatch: outer loops = boundaries, inner loops = openings
  (setq h (hasr:newhatch))
  (foreach o outs (vla-AppendOuterLoop h (hasr:loop o)))
  (foreach o opens (vla-AppendInnerLoop h (hasr:loop o)))
  (vla-Evaluate h)
  (setq net (vla-get-Area h))
  (foreach o tmp (vla-Delete o))
  (setq bbs (hasr:bb h) hgt (max 0.1 (* 0.009 (- (caddr bbs) (car bbs)))))
  (hasr:label (strcat el ": إجمالي " (hasr:r2 gross) " - خصم " (hasr:r2 ded) " = صافي " (hasr:r2 (- gross ded)) " م2")
              (list (/ (+ (car bbs) (caddr bbs)) 2.0) (- (cadr bbs) (* 6 hgt)) 0.0) hgt)
  (if (not (equal net (- gross ded) 0.01))
    (prompt (strcat "\nتنبيه: مساحة الهاتش " (hasr:r2 net) " لا تساوي الإجمالي - الخصم " (hasr:r2 (- gross ded))
                    " — راجع تداخل الحدود أو فتحات خارج الحدود.")))
  (prompt (strcat "\n" el ": إجمالي " (hasr:r2 gross) " - خصم " (hasr:r2 ded) " = " (hasr:r2 (- gross ded)) " م2"))
  (princ))

;;; ------------------------------------------------------------------ HASRPLAN
(defun c:HASRPLAN (/ el en obj per hh faces gate L pt x y f k segs h tot hgt pl arr pts)
  (hasr:layer "QTY-AREA" 30) (hasr:layer "QTY-NOTES" 5)
  (setq el (getstring T "\nاسم العنصر (مثال: السور): "))
  (setq en (car (entsel "\nاختر خط المسقط المغلق: ")))
  (if (not en) (exit))
  (setq obj (vlax-ename->vla-object en) per (vla-get-Length obj))
  (setq hh (getreal "\nالارتفاع بالمتر: "))
  (setq faces (getint "\nعدد الأوجه <1>: ")) (if (not faces) (setq faces 1))
  (setq gate (getreal "\nطول البوابات / الفتحات على المحيط بالمتر <0>: ")) (if (not gate) (setq gate 0.0))
  (setq L (- per gate) tot (* L hh faces))
  (hasr:add el (if (> gate 0) (strcat "المحيط - " (hasr:r2 gate) " فتحات") "المحيط") 1 L hh faces tot)
  (setq pt (getpoint "\nنقطة وضع المفرود (الركن الأيسر السفلي): "))
  (if pt
    (progn
      ;; segment lengths of the polyline; gate taken from the longest segment
      (setq segs nil k 0 pts (vlax-get obj 'Coordinates))
      (while (< k (/ (length pts) 2))
        (setq segs (cons (distance (list (nth (* 2 k) pts) (nth (1+ (* 2 k)) pts))
                                   (list (nth (* 2 (rem (1+ k) (/ (length pts) 2))) pts)
                                         (nth (1+ (* 2 (rem (1+ k) (/ (length pts) 2)))) pts))) segs)
              k (1+ k)))
      (setq segs (reverse segs))
      (if (> gate 0)
        (setq segs (subst (- (apply 'max segs) gate) (apply 'max segs) segs)))
      (setq hgt (max 0.15 (min 1.2 (/ hh 3.5))) y (cadr pt) f 0)
      (repeat faces
        (setq x (car pt))
        (foreach s segs
          (setq arr (vlax-make-safearray vlax-vbDouble (cons 0 7)))
          (vlax-safearray-fill arr (list x y (+ x s) y (+ x s) (+ y hh) x (+ y hh)))
          (setq pl (vla-AddLightWeightPolyline (hasr:ms) arr))
          (vla-put-Closed pl :vlax-true) (vla-put-Layer pl "QTY-AREA")
          (setq h (hasr:newhatch))
          (vla-AppendOuterLoop h (hasr:loop pl)) (vla-Evaluate h)
          (hasr:label (strcat (hasr:r2 s) " × " (rtos hh 2 4)) (list (+ x (/ s 2.0)) (+ y (/ hh 2.0)) 0.0) hgt)
          (setq x (+ x s (max 1.0 (* 2 hgt)))))
        (setq f (1+ f))
        (hasr:label (strcat "مفرود " el (if (> faces 1) (strcat " - الوجه " (itoa f)) "") " = "
                            (hasr:r2 (* L hh)) " م2")
                    (list (/ (+ (car pt) x) 2.0) (+ y hh (* 2.5 hgt)) 0.0) (* 1.3 hgt))
        (setq y (- y hh (* 9 hgt))))))
  (prompt (strcat "\n" el ": (" (hasr:r2 per) " - " (hasr:r2 gate) ") × " (rtos hh 2 4) " × " (itoa faces)
                  " = " (hasr:r2 tot) " م2"))
  (princ))

;;; ------------------------------------------------------------------ helpers
(defun hasr:elements (/ out)
  (foreach r *hasr-rows* (if (not (member (car r) out)) (setq out (append out (list (car r))))))
  out)
(defun hasr:total (/ t0) (setq t0 0.0) (foreach r *hasr-rows* (setq t0 (+ t0 (nth 6 r)))) t0)

;;; ------------------------------------------------------------------ HASRTABLE
(defun c:HASRTABLE (/ pt nrows tb r i el sub hgt hdr)
  (if (not *hasr-rows*) (progn (prompt "\nلا توجد بنود — استخدم HASR و HASRPLAN أولاً.") (exit)))
  (hasr:layer "QTY-TABLE" 7)
  (setq pt (getpoint "\nنقطة وضع الجدول (الركن الأيسر العلوي): "))
  (setq hgt (getreal "\nارتفاع النص <0.4>: ")) (if (not hgt) (setq hgt 0.4))
  (setq nrows (+ 3 (length *hasr-rows*) (length (hasr:elements))))
  (setq tb (vla-AddTable (hasr:ms) (vlax-3d-point pt) nrows 9 (* hgt 2.2) (* hgt 7)))
  (vla-put-Layer tb "QTY-TABLE")
  (vla-SetTextHeight tb (+ acDataRow acHeaderRow acTitleRow) hgt)
  (vla-SetText tb 0 0 "جدول حصر المساحات")
  (setq hdr '("م" "العنصر" "البند" "العدد" "الطول م" "الارتفاع م" "الأوجه" "المساحة م2" "النوع") i 0)
  (foreach c hdr (vla-SetText tb 1 i c) (setq i (1+ i)))
  (setq r 2 i 0)
  (foreach el (hasr:elements)
    (setq sub 0.0)
    (foreach row *hasr-rows*
      (if (= (car row) el)
        (progn
          (setq i (1+ i) sub (+ sub (nth 6 row)))
          (vla-SetText tb r 0 (itoa i)) (vla-SetText tb r 1 el) (vla-SetText tb r 2 (nth 1 row))
          (vla-SetText tb r 3 (itoa (nth 2 row)))
          (vla-SetText tb r 4 (if (nth 3 row) (hasr:r2 (nth 3 row)) "—"))
          (vla-SetText tb r 5 (if (nth 4 row) (rtos (nth 4 row) 2 4) "—"))
          (vla-SetText tb r 6 (itoa (nth 5 row)))
          (vla-SetText tb r 7 (hasr:r2 (nth 6 row)))
          (vla-SetText tb r 8 (if (< (nth 6 row) 0) "خصم" "إضافة"))
          (setq r (1+ r)))))
    (vla-SetText tb r 1 (strcat "صافي " el)) (vla-SetText tb r 7 (hasr:r2 sub))
    (setq r (1+ r)))
  (vla-SetText tb r 1 "الصافي العام") (vla-SetText tb r 7 (hasr:r2 (hasr:total)))
  (prompt (strcat "\nالصافي العام = " (hasr:r2 (hasr:total)) " م2"))
  (princ))

;;; ------------------------------------------------------------------ HASRCSV  (UTF-16, opens in Excel)
(defun c:HASRCSV (/ fn fso f q)
  (if (not *hasr-rows*) (progn (prompt "\nلا توجد بنود.") (exit)))
  (setq fn (getfiled "حفظ الحصر" (strcat (getvar "DWGPREFIX") "hasr") "csv" 1))
  (if (not fn) (exit))
  (setq fso (vlax-create-object "Scripting.FileSystemObject"))
  (setq f (vlax-invoke fso 'CreateTextFile fn :vlax-true :vlax-true))
  (defun q (x) (if x (if (numberp x) (rtos x 2 4) x) ""))
  (vlax-invoke f 'WriteLine "العنصر\tالبند\tالعدد\tالطول\tالارتفاع\tالأوجه\tالمساحة")
  (foreach r *hasr-rows*
    (vlax-invoke f 'WriteLine
      (strcat (q (nth 0 r)) "\t" (q (nth 1 r)) "\t" (itoa (nth 2 r)) "\t" (q (nth 3 r)) "\t"
              (q (nth 4 r)) "\t" (itoa (nth 5 r)) "\t" (q (nth 6 r)))))
  (vlax-invoke f 'WriteLine (strcat "الصافي العام\t\t\t\t\t\t" (rtos (hasr:total) 2 4)))
  (vlax-invoke f 'Close)
  (vlax-release-object fso)
  (prompt (strcat "\nحُفظ: " fn))
  (princ))

;;; ------------------------------------------------------------------ HASRSUM / HASRRESET
(defun c:HASRSUM (/ ss i t0)
  (setq ss (ssget "X" '((0 . "HATCH") (8 . "QTY-AREA"))) t0 0.0 i 0)
  (if ss (repeat (sslength ss) (setq t0 (+ t0 (vla-get-Area (vlax-ename->vla-object (ssname ss i)))) i (1+ i))))
  (prompt (strcat "\nمجموع هاتشات QTY-AREA = " (rtos t0 2 4) " م2 | مجموع البنود = " (rtos (hasr:total) 2 4)))
  (princ))
(defun c:HASRRESET () (setq *hasr-rows* nil) (prompt "\nمُسحت البنود المسجلة.") (princ))

(prompt "\nhasr.lsp: الأوامر HASR, HASRPLAN, HASRTABLE, HASRCSV, HASRSUM, HASRRESET")
(princ)
