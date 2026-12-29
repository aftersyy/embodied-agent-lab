group('04 | Glazed plate')
plate=null('Ceramic plate',(.031,-.171,0))
plate.scale=(1.005,1.08,1)
cer.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.04
cer.node_tree.nodes['Principled BSDF'].inputs['Coat Weight'].default_value=.16
cer.node_tree.nodes['Principled BSDF'].inputs['Coat Roughness'].default_value=.04
cer.node_tree.nodes['Principled BSDF'].inputs['Specular IOR Level'].default_value=.23
pr=[(.0001,.006),(.058,.004),(.063,.002),(.064,0),(.069,0),(.071,.004),(.079,.005),(.094,.01),(.101,.014),(.105,.02),(.106,.025),(.1055,.027),(.104,.028),(.102,.0278),(.1,.025),(.097,.021),(.093,.017),(.087,.0135),(.078,.011),(.07,.010),(.062,.0095),(.0001,.0095)]
o=lathe('Shallow plate',pr,cer,plate,nv=160)
shade=np.array([.19,.19,.18,.17,.17,.18,.2,.2,.22,.235,.35,.51,.41,.34,.33,.288,.26,.292,.326,.32,.324,.342])
illum(cer,o,np.repeat(shade*1.215,160)[:,None]*[1.02,1.025,1.038])
