import time
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

class OrderScreen:

    def __init__(self):
        font_path = Path('C:\\Windows\\Fonts\\malgun.ttf')
        if not font_path.is_file():
            raise FileNotFoundError('Windows 맑은 고딕 글꼴을 찾지 못했습니다.')
        self.font = ImageFont.truetype(str(font_path), 25)
        self.small = ImageFont.truetype(str(font_path), 21)
        self.last_signature = None
        self.last_state = None
        self.pending_audio = []
        self.audio_status = '음성 안내 대기'

    def play(self, track, description):
        self.audio_status = f'가상 MP3: {track:04d}.mp3 · {description}'
        print(f'[가상 MP3 명령] ATmega에 재생 요청 → /mp3/{track:04d}.mp3 · {description}')

    def schedule(self, track, description):
        self.pending_audio.append((time.monotonic() + 5, track, description))

    def update_audio(self, state, survey, data):
        previous_state = self.last_state
        if state == 'SURVEY' and survey is not None:
            signature = (state, survey.section, survey.confirming)
        else:
            signature = (state,)
        if signature != self.last_signature:
            self.last_signature = signature
            self.pending_audio.clear()
            if state == 'ASK':
                self.play(1, '시작 안내')
            elif state == 'SURVEY' and survey is not None:
                if survey.confirming:
                    self.audio_status = '최종 확인: 기존 MP3에 전용 트랙 없음'
                else:
                    field = survey.sections[survey.section][0]
                    tracks = {'soda': (2, '탄산 선택 안내'), 'alcohol': (3, '술 선택 안내'), 'syrup': (4, '맛 선택 안내')}
                    if field in tracks:
                        self.play(*tracks[field])
                    else:
                        self.audio_status = '비율 선택: 화면으로 안내'
            elif state == 'SURVEY':
                self.audio_status = '재주문 최종 확인: 화면으로 안내'
            elif state == 'MAKING':
                self.play(5, '제조 안내')
                recipe = data.get('recipe') or {}
                pumps = recipe.get('pump_ms', {})
                selection = recipe.get('selection', {})
                contains_alcohol = bool(selection.get('alcohol')) if 'alcohol' in selection else any((str(ch) in ('1', '2') for ch in pumps))
                if contains_alcohol:
                    self.schedule(8, '술 포함 제조 음악')
                else:
                    self.schedule(7, '무알코올 제조 음악')
            elif state == 'RESET':
                stage = str(data.get('stage', ''))
                if previous_state == 'MAKING' and stage.startswith('Done!'):
                    self.play(6, '제조 완료 안내')
                    self.schedule(9, '완료 음악')
                else:
                    self.audio_status = '가상 MP3 정지'
                    print('[가상 MP3 명령] 정지')
            elif state == 'WAIT':
                self.audio_status = '음성 안내 대기'
        self.last_state = state
        now = time.monotonic()
        for item in list(self.pending_audio):
            due, track, description = item
            if now >= due:
                self.play(track, description)
                self.pending_audio.remove(item)

    def wrap(self, draw, text, max_width, font):
        lines = []
        current = ''
        for char in str(text):
            if current and draw.textlength(current + char, font=font) > max_width:
                lines.append(current)
                current = char
            else:
                current += char
        if current:
            lines.append(current)
        return lines or ['']

    def render(self, frame, data):
        state = data.get('state', 'WAIT')
        survey = data.get('survey')
        reorder = data.get('reorder')
        previous = data.get('previous')
        customer_id = data.get('customer_id')
        self.update_audio(state, survey, data)
        titles = {'WAIT': '고객 확인 중', 'ASK': '주문 시작', 'SURVEY': '맞춤 음료 선택', 'MAKING': '가상 제조 중', 'RESET': '이번 주문 종료'}
        title = titles.get(state, state)
        if state == 'WAIT':
            question = '카메라 앞에 한 명씩 서주세요.'
            help_text = '얼굴과 양팔이 함께 보이도록 서주세요.'
        elif state == 'ASK':
            if previous and previous[1]:
                question = f'지난 주문: {previous[0]}'
                help_text = 'O·네·1: 재주문 확인 / X·아니요·2: 신규 주문'
            else:
                question = '새로운 맞춤 음료를 선택할까요?'
                help_text = 'O·네·1: 선택 시작'
        elif state == 'SURVEY':
            if reorder is not None:
                question = f'이전 주문을 이대로 제조할까요? {reorder[0]}'
                help_text = 'O·네·1: 제조 / X·아니요·2: 새로 선택'
            elif survey is not None and survey.confirming:
                menu, _ = survey.build_recipe()
                question = f'이대로 제조할까요? {menu}'
                help_text = 'O·네·1: 제조 / X·아니요·2: 처음부터'
            elif survey is not None:
                _, label, options = survey.sections[survey.section]
                _, choice = options[survey.option]
                question = f'{label}: {choice}로 할까요?'
                help_text = 'O·네·1: 확정 / X·아니요·2: 다음 선택지'
            else:
                question = '선택 정보를 확인하고 있습니다.'
                help_text = ''
        elif state == 'MAKING':
            stage = str(data.get('stage', ''))
            question = stage if stage else '제조 준비 중'
            help_text = '실제 기계는 작동하지 않습니다. '
        else:
            stage = str(data.get('stage', ''))
            if stage.startswith('Done!'):
                question = '가상 제조가 완료됐습니다. 음료를 가져가세요.'
            else:
                question = '주문이 취소됐습니다.'
            help_text = '화면 밖으로 3초 이상 나가면 다음 주문을 시작합니다.'
        if state == 'WAIT':
            customer_text = '고객 식별 대기'
        elif customer_id:
            customer_text = f'고객 ID: {customer_id}'
        else:
            customer_text = '미등록 고객 · 개인 주문 기록 저장 안 함'
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        width, height = image.size
        measure = ImageDraw.Draw(image)
        rows = []
        for text, font, color in [(title + ' · ' + customer_text, self.font, '#67E8F9'), (question, self.font, '#FFFFFF'), (help_text, self.small, '#FDE68A'), (self.audio_status, self.small, '#CBD5E1')]:
            for line in self.wrap(measure, text, width - 40, font):
                rows.append((line, font, color))
        panel_height = 24 + len(rows) * 34
        canvas = Image.new('RGB', (width, height + panel_height), '#111827')
        canvas.paste(image, (0, 0))
        draw = ImageDraw.Draw(canvas)
        y = height + 10
        for text, font, color in rows:
            draw.text((20, y), text, font=font, fill=color)
            y += 34
        return cv2.cvtColor(np.array(canvas), cv2.COLOR_RGB2BGR)
