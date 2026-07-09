from pptx import Presentation
p=Presentation('MISSION 2030.pptx')
for i,s in enumerate(p.slides):
    print('=== Slide', i+1, '===')
    for j,sh in enumerate(s.shapes):
        if sh.has_text_frame:
            print(f'[shape {j}]', repr(sh.text_frame.text))
