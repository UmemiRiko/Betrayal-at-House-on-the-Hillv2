"""Chinese narrative text checked against the user-supplied event-card atlas.

Source: tmp.zip/research/4.jpg, using each event's existing source_locator.
Only narrative fields are overlaid; rolls, ranges and mechanical effects stay
in the reviewed component catalog. Blank outcome stories mean the card prints
only an effect there, so no new fiction is invented.
"""

FLAVOR = {
    'a_moment_of_hope': '这个房间让你莫名感到安心。似乎有什么正在抵抗这座屋子的邪恶。',
    'angry_being': '它从你身旁墙上的黏液中冒了出来。',
    'bloody_vision': '房间的墙壁被鲜血浸湿。血从天花板滴落，沿着墙壁流下，淌过家具，落到你的鞋上。眨眼间，一切又消失了。',
    'burning_man': '一个浑身着火的男人跑过房间。他的皮肤鼓起水泡，龟裂剥落，只剩一颗燃烧的骷髅头。它哐当落地，弹跳、翻滚，随后消失。',
    'closet_door': '壁橱门开着……只有一条缝。里面一定有什么东西。',
    'creepy_crawlies': '成千上万只虫子从你的皮肤里涌出，钻到衣服下面，爬进你的头发。',
    'creepy_puppet': '你看见一个让人浑身发毛的娃娃。它举着一支小长矛，朝你猛扑过来。',
    'debris': '灰泥从墙壁和天花板上纷纷坠落。',
    'disquieting_sounds': '婴儿在哭泣，像是迷路后被人遗弃。随后是一声尖叫。玻璃碎裂的脆响。然后，一片寂静。',
    'drip_drip_drip': '那声音有节奏地响着，像针一样一下下刺进你的脑袋。',
    'footsteps': '地板缓缓发出吱呀声。尘土扬起，肮脏的地面上出现一串脚印。可就在脚印来到你身边时，它们消失了。',
    'funeral': '你看见一口敞开的棺材。你就躺在里面。',
    'grave_dirt': '房间里覆着厚厚一层泥土。泥土沾上皮肤，呛进肺里，你忍不住咳嗽。',
    'groundskeeper': '你转身看见一个穿着园丁服的男人。他举起铁铲向你冲来。离你的脸只剩几英寸时，他消失了，只留下泥泞的脚印。',
    'hanged_men': '一阵微风让房间冷了下来。三个男人悬在你眼前，吊着他们的是磨损的绳索。他们用冰冷、死寂的双眼盯着你。三具身体无声摇晃，随后化作尘土落下。你开始窒息。',
    'hideous_shriek': '起初像是低语，最后却变成了撕裂灵魂的尖叫。',
    'image_in_the_mirror_give': '房间里有一面古老的镜子。镜中惊恐的你竟自行活动起来。你意识到，那是另一个时间里的自己。你得帮助镜中的自己，于是在镜面上写下：“这个会有帮助。”然后，你把一件物品递进镜子。',
    'image_in_the_mirror_receive': '房间里有一面古老的镜子。镜中惊恐的你竟自行活动起来。你意识到，那是另一个时间里的自己。镜中的你写下：“这个会有帮助。”随后，从镜子里递给你一件物品。',
    'it_is_meant_to_be': '你瘫倒在地，未来的种种景象不断涌入脑海。',
    'jonahs_turn': '两个男孩正在玩木陀螺。“乔纳，你想玩一回吗？”其中一个问。“不，”乔纳说，“每一回都得归我。”他拿起陀螺砸向另一个男孩的脸。男孩倒下了，乔纳却继续殴打他，直到两人的身影渐渐消失。',
    'lights_out': '你的手电筒熄灭了。别担心，别人那儿一定有电池。',
    'locked_safe': '一幅肖像画后藏着嵌墙保险箱。当然，它装有陷阱。',
    'mists_from_the_walls': '迷雾从墙壁里涌出。雾中浮现一张张面孔，有人的……也有非人的。',
    'mystic_slide': '你脚下的地板突然塌陷。',
    'night_view': '你看见一对幽灵般的男女在庭院里漫步，身着最体面的婚礼服装，静静走着。',
    'phone_call': '房间里的电话响了。你不由自主地接起电话。听筒里传来一位慈祥老太太的声音……',
    'possession': '一道阴影从墙上剥离。你惊愕地站着，阴影包围了你，让你从心底感到冰冷。',
    'revolving_wall': '墙壁旋转着，转到了另一个位置。',
    'rotten': '这房间的气味，太可怕了。像死亡，像鲜血，像屠宰场。',
    'secret_passage': '一段墙壁滑开，露出后面一条发霉的隧道。',
    'secret_stairs': '可怕的吱呀声在四周回荡。你发现了一条隐秘的楼梯。',
    'shrieking_wind': '风渐渐增强，由低沉的呼啸变成刺耳的尖嚎。',
    'silence': '地下，一切都安静了。就连呼吸声也消失了。',
    'skeletons': '母亲和孩子，死后仍然相拥。',
    'smoke': '烟雾在你周围翻涌。你一边咳嗽，一边擦去眼泪。',
    'something_hidden': '这个房间有些不对劲，可究竟是什么？那个念头在你脑海深处若隐若现。',
    'something_slimy': '什么缠住了你的脚踝？虫子？触手？还是一只死人的手？',
    'spider': '一只拳头大的蜘蛛落在你的肩上……然后爬进你的头发。',
    'the_beckoning': '外面。你必须到外面去。飞向自由！',
    'the_lost_one': '一个穿着南北战争时期裙装的女人向你招手。你陷入了恍惚。',
    'the_voice': '“我在地板下面，埋在地板下面……”那个声音低语了一次，便消失了。',
    'the_walls': '房间很暖。血肉般的墙壁随着稳定的心跳脉动。你的心脏也跟上了屋子的节奏。你被吸进墙里……又从另一个地方钻了出来。',
    'webs': '你随手想拨开几缕蛛网……可怎么也拨不掉。它们黏住了你。',
    'what_the': '你沿原路回望，却什么也没看见。原本的房间不见了，只剩空空的雾气。',
    'whoops': '你感觉脚下踩着一具身体。还没来得及跳开，就被撞倒在地。一个咯咯笑着的声音渐渐跑远。',
}

# (rule index, outcome index): story printed next to the existing result.
OUTCOMES = {
    'angry_being': {(0, 0): '你逃脱了。'},
    'bloody_vision': {(0, 0): '你看见了自己。'},
    'burning_man': {(0, 0): '你只是觉得脖颈有些发热，除此之外安然无恙。',
                    (0, 1): '出去，出去，你必须出去！',
                    (0, 2): '你浑身燃起火焰！你拼命将火扑灭。'},
    'creepy_crawlies': {(0, 0): '你眨了眨眼，虫子全都不见了。'},
    'debris': {(0, 0): '你躲过了坠落的灰泥。', (0, 1): '你被碎屑掩埋了。', (0, 2): '你被碎屑掩埋了。'},
    'funeral': {(0, 0): '你眨了眨眼，幻象消失了。', (0, 1): '这幅景象让你心神不宁。',
                (0, 2): '你真的躺在棺材里。你拼命挖开泥土，爬了出来。'},
    'grave_dirt': {(0, 0): '你把泥土抖落。', (0, 1): '有什么不对劲。'},
    'groundskeeper': {(0, 0): '你在泥里发现了什么。',
                      (0, 1): '园丁再次出现，举起铁铲朝你的脸挥来。'},
    'hideous_shriek': {(0, 0): '你抵抗住了那声音。'},
    'mists_from_the_walls': {(0, 0): '那些面孔只是光影的把戏。一切都好。'},
    'mystic_slide': {(1, 0): '你控制住了在滑道中下滑的方向。'},
    'night_view': {(0, 0): '你认出他们曾是这座屋子的住客。你呼唤他们的名字，他们转过身，向你低诉屋子里的黑暗秘密。',
                   (0, 1): '你惊恐地退开，再也看不下去。'},
    'phone_call': {(0, 0): '“茶和蛋糕！茶和蛋糕！我一直最喜欢你啦！”',
                   (0, 1): '“我一直在这儿陪你，小宝贝。看着你……”',
                   (0, 2): '“我在这儿，小甜心！亲我一下！”',
                   (0, 3): '“坏孩子必须受罚！”'},
    'possession': {(0, 0): '你抵抗住了阴影的侵蚀。', (0, 1): '阴影吸走了你的精力。'},
    'revolving_wall': {(1, 0): '你找到了隐藏的开关，穿到了墙的另一侧。',
                       (1, 1): '你找不到隐藏的开关，无法穿过去。'},
    'rotten': {(0, 0): '只是些难闻的气味，没什么大不了。', (0, 3): '你恶心得弯下腰。'},
    'shrieking_wind': {(0, 0): '你站稳了脚跟。', (0, 1): '狂风将你掀倒。',
                       (0, 2): '狂风让你脊背发凉。', (0, 3): '狂风重重地将你掀倒。'},
    'silence': {(0, 0): '你平静地等待听觉恢复。', (0, 1): '你张口尖叫，却发不出一点声音。',
                (0, 2): '你惊慌失措。'},
    'skeletons': {(1, 1): '你翻找了一番，却一无所获。'},
    'something_hidden': {(0, 0): '一段墙壁滑开，露出一个壁龛。',
                          (0, 1): '你始终想不明白，这让你几乎发疯。'},
    'something_slimy': {(0, 0): '你挣脱了。'},
    'spider': {(0, 0): '它不见了。', (0, 1): '它咬了你一口。', (0, 2): '它从你身上咬下一块肉。'},
    'the_beckoning': {(0, 0): '你从边缘退了回来。', (0, 1): '你跳向了露台！'},
    'the_lost_one': {(0, 0): '你从恍惚中清醒过来。'},
    'the_voice': {(0, 0): '你在地板下面找到了什么。', (0, 1): '你又挖又找，却始终寻不到那个声音。'},
    'webs': {(0, 0): '你挣脱了。', (0, 1): '你被缠住了。'},
}


def apply_event_narratives(catalog):
    events = {cid for cid, card in catalog.cards.items() if card['type'] == 'event'}
    if set(FLAVOR) != events or not set(OUTCOMES) <= events:
        raise ValueError('事件故事覆盖范围与基础45张事件牌不一致')
    for cid, text in FLAVOR.items():
        catalog.cards[cid]['flavor_zh'] = text
    catalog.cards['spider']['rules'][0]['story_zh'] = '你可以迅速将蜘蛛掸掉（速度检定），也可以强忍恐惧，一动不动（理智检定）。'
    for cid, entries in OUTCOMES.items():
        for (rule_index, outcome_index), text in entries.items():
            catalog.cards[cid]['rules'][rule_index]['outcomes'][outcome_index]['story_zh'] = text
