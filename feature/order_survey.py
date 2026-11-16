class OrderSurvey:

    def __init__(self):
        self.values = {}
        self.section = 0
        self.option = 0
        self.confirming = False
        self.sections = [('soda', '탄산 선택', [(1, '탄산수'), (0, '일반 물')]), ('alcohol', '술 선택', [(0, '무알코올'), (1, '알코올'), (2, '위스키')]), ('alc_ratio', '술 비율', [(1, '10퍼센트'), (2, '20퍼센트'), (3, '30퍼센트')]), ('syrup', '시럽 선택', [(1, '레몬'), (2, '복숭아'), (3, '자몽')]), ('syrup_ratio', '시럽 비율', [(1, '10퍼센트'), (2, '20퍼센트'), (3, '30퍼센트')])]

    def show(self):
        print('\n' + '=' * 40)
        if self.confirming:
            menu, recipe = self.build_recipe()
            print('[최종 주문 확인]')
            print(menu)
            print('기준 용량: 140mL')
            print('가상 펌프 설정:', recipe['pump_ms'])
            print('이대로 가상 제조할까요?')
            print('O / 네 / 1: 제조')
            print('X / 아니요 / 2: 처음부터 다시 선택')
        else:
            _, title, options = self.sections[self.section]
            _, label = options[self.option]
            print(f'[{title}] {label}로 할까요?')
            print('O / 네 / 1: 이 항목 선택')
            print('X / 아니요 / 2: 다음 선택지')
        print('모션은 팔을 내렸다가 다시 만들어주세요.')
        print('=' * 40)

    def _answer_before_binary(self, yes):
        if self.confirming:
            if yes:
                return self.build_recipe()
            self.__init__()
            self.show()
            return None
        field, _, options = self.sections[self.section]
        if not yes:
            self.option = (self.option + 1) % len(options)
            self.show()
            return None
        self.values[field] = options[self.option][0]
        self.section += 1
        self.option = 0
        if self.section == 2 and self.values.get('alcohol') == 0:
            self.values['alc_ratio'] = 0
            self.section += 1
        if self.section >= len(self.sections):
            self.confirming = True
        self.show()
        return None

    def build_recipe(self):
        v = self.values
        total_ml = 140
        alcohol_ml = (total_ml * v['alc_ratio'] + 5) // 10 if v['alcohol'] else 0
        syrup_ml = (total_ml * v['syrup_ratio'] + 5) // 10
        base_ml = total_ml - alcohol_ml - syrup_ml
        if base_ml <= 0:
            raise ValueError('배합 비율 오류')
        pumps = {}
        if v['alcohol']:
            pumps[str(v['alcohol'])] = (alcohol_ml * 7600 + 5) // 10
        pumps[str(v['syrup'] + 2)] = {1: 5000, 2: 7000, 3: 9000}[v['syrup_ratio']]
        pumps['7' if v['soda'] else '6'] = (base_ml * 4000 + 25) // 50
        if any((not 1 <= duration <= 45000 for duration in pumps.values())):
            raise ValueError('펌프 작동 시간 범위 오류')
        syrup_name = {1: '레몬', 2: '복숭아', 3: '자몽'}[v['syrup']]
        base_name = '탄산수' if v['soda'] else '일반 물'
        if v['alcohol']:
            alcohol_name = {1: '알코올', 2: '위스키'}[v['alcohol']]
            alcohol_text = f"{alcohol_name} {v['alc_ratio'] * 10}%"
        else:
            alcohol_text = '무알코올'
        menu = f"{syrup_name} / {base_name} / {alcohol_text} / 시럽 {v['syrup_ratio'] * 10}%"
        recipe = {'pump_ms': pumps, 'selection': dict(v), 'total_ml': total_ml, 'mode': 'simulation'}
        return (menu, recipe)

    def answer(self, yes):
        if not self.confirming:
            field = self.sections[self.section][0]
            if field == 'soda':
                self.option = 0 if yes else 1
                return self._answer_before_binary(True)
        return self._answer_before_binary(yes)
