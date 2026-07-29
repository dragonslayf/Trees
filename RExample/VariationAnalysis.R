rm(list = ls())
setwd("D:\\01-ITCD\\VariationAnalysis\\Input")
# .libPaths("D:\\Software\\R\\R-4.3.2\\library")
library(rio)
library(tidyverse)
library(readxl)
# library(asremlPlus)
library(lme4)
library(Matrix)
# help(package = "asreml")



CrownDiaArea <- import("CrownDiameterArea.xlsx")
# TreeHeight <- import("TreeHeight.xlsx")
TreeHeight <- read_excel("TreeHeight.xlsx", sheet = 2)
TreeDBH <- import("DBH.xlsx")


# DBH 
head(TreeDBH)
# TreeDBH$`DBH-2` <- as.numeric(TreeDBH$`DBH-2`)
# TreeDBH$`DBH-3` <- as.numeric(TreeDBH$`DBH-3`)

# TreeDBH$Rep <- ifelse(duplicated(TreeDBH[, 1]) | duplicated(TreeDBH[, 1], fromLast = TRUE), "R", "")
# export(TreeDBH, "TreeDBH.xlsx")


TreeDBH1 <- TreeDBH %>%
  pivot_longer(cols = 2:7,names_to = "Num", values_to = "DBH")
  
# TreeDBH1 <- na.omit(TreeDBH1)
head(TreeDBH1)


TreeDBHR <- TreeDBH1 %>% 
  filter(Rep %in% c("R1", "R2", "R3"))
TreeDBHR1 <- TreeDBHR %>% 
  mutate(clone_numb = paste(TreeDBHR$Clone, substr(TreeDBHR$Num, 4,4),
                            TreeDBHR$Rep, sep = "-"))
TreeDBHNA <- TreeDBH1[is.na(TreeDBH1$Rep), ]
TreeDBHNA1 <- TreeDBHNA %>% 
  mutate(clone_numb = paste(TreeDBHNA$Clone, substr(TreeDBHNA$Num, 4,4), sep = "-"))

TreeDBHCN <- rbind(TreeDBHR1, TreeDBHNA1)

# CrownDiaArea + TreeHeight
head(CrownDiaArea)
head(TreeHeight)
CrownDiaArea_H <- CrownDiaArea
CrownDiaArea_H$TreePosX <- NA
CrownDiaArea_H$TreePosY <- NA
CrownDiaArea_H$TreeHeight <- NA

for (i in 1:nrow(TreeHeight)){
  inside <- TreeHeight$TreePosX[i] >=CrownDiaArea_H$xmin &
    TreeHeight$TreePosX[i] <= CrownDiaArea_H$xmax &
    TreeHeight$TreePosY[i] >= CrownDiaArea_H$ymin &
    TreeHeight$TreePosY[i] <= CrownDiaArea_H$ymax
  
  if (any(inside)) {
    # first_match <- which(inside)[1]
    CrownDiaArea_H$TreePosX[which(inside)[1]] <- TreeHeight$TreePosX[i]
    CrownDiaArea_H$TreePosY[which(inside)[1]] <- TreeHeight$TreePosY[i]
    CrownDiaArea_H$TreeHeight[which(inside)[1]] <- TreeHeight$TreeHeight[i]
  }
  
}

head(CrownDiaArea_H)

# CrownDiaArea_H + DBH
head(TreeDBHCN)
Dia_Area_H_DBH <- merge(CrownDiaArea_H, TreeDBHCN, by = "clone_numb")
head(Dia_Area_H_DBH)
CloneandNum <- str_split_fixed(Dia_Area_H_DBH$clone_numb, '-', 2)
CloneandNum <- as.data.frame(CloneandNum)
CloneandNum$V3 <- as.data.frame( str_split_fixed(CloneandNum$V2, '-', 2))$V1

Vardata <- Dia_Area_H_DBH %>% 
  mutate(Numb = CloneandNum$V3) %>% 
  select(clone_numb, Clone, Numb, length, area, height, DBH) 

head(Vardata)
Vardata <- na.omit(Vardata)

# export(Vardata, "allpheno_data_20260304.xlsx")

xiaohubei <- Vardata %>% filter(Clone <= 400) 
mulin <- Vardata %>% filter(Clone > 400)
# export(xiaohubei, "xiaohubei_trait.xlsx")
# export(mulin, "mulin_trait.xlsx")
length(unique(xiaohubei$Clone))
length(unique(mulin$Clone))

range(xiaohubei$height)
range(xiaohubei$DBH)
range(xiaohubei$length)
range(xiaohubei$area)

range(mulin$height)
range(mulin$DBH)
range(mulin$length)
range(mulin$area)

xiaohubei %>% 
  summarise(height_mean = mean(height),
            DBH_mean = mean(DBH),
            Length_mean = mean(length),
            area_mean = mean(area))

mulin %>% 
  summarise(height_mean = mean(height),
            DBH_mean = mean(DBH),
            Length_mean = mean(length),
            area_mean = mean(area))

xiaohubei %>% 
  summarise(height_sd = sd(height),
            DBH_sd = sd(DBH),
            Length_sd = sd(length),
            area_sd = sd(area))

mulin %>% 
  summarise(height_sd = sd(height),
            DBH_sd = sd(DBH),
            Length_sd = sd(length),
            area_sd = sd(area))

xiaohubei$Clone <- as.factor(xiaohubei$Clone)
xiaohubei$Numb <- as.factor(xiaohubei$Numb)

# mod <- aov(length ~ Clone+Numb, data = xiaohubei)
# summary(mod)
# # MSv = 1.054
# MSv = 1.0817
# # MSv = 2.7785
# MSe = 0.7923
# Vg = (MSv-MSe)/3
# Vg
# h2 = Vg/(Vg+MSe)
# h2

# xiaohubei-------------------------------------------------------------------------
# mod_W_1 <- lmer(length ~ (1|Clone) + (1|Numb), data = xiaohubei)
head(xiaohubei)
XHB_unique_sorted <- sort(unique(xiaohubei$Clone))
XHBClone_df <- data.frame(SortedUniqueValues = XHB_unique_sorted)
# export(XHBClone_df, "XHBClone.xlsx")


mod_W_1 <- lmer(area ~ (1|Clone) + Numb, data = xiaohubei)
summary(mod_W_1)

# 提取方差分量
vc <- VarCorr(mod_W_1)
print(vc)
sigma_g <- vc$Clone[[1]]  # Clone的方差
sigma_e <- attr(vc, "sc")^2       # 残差方差

# 计算遗传力
H2 <- sigma_g / (sigma_g + sigma_e)

sigma_g
sigma_e
H2

BLUP <- ranef(mod_W_1)
blup_clone <- BLUP$Clone

blup_clone$Trait <- "Area"
names(blup_clone) <- c("BLUP", "Area")

head(blup_clone)

XHB_Area <- blup_clone

head(blup_clone)

# head(XHB_Area)
# XHB_BLUP <- rbind(XHB_height, XHB_DBH, XHB_Diameter, XHB_Area)
# export(XHB_height, "XHB_height.xlsx")
# export(XHB_DBH, "XHB_DBH.xlsx")
# export(XHB_Diameter, "XHB_Diameter.xlsx")
# export(XHB_Area, "XHB_Area.xlsx")


blup_clone %>% ggplot(aes(x = BLUP)) +
  geom_histogram(aes(y = ..density..),  # 使用密度而非频数
                 binwidth = 0.5,          # 设置分箱宽度
                 fill = "skyblue", 
                 color = "black",
                 alpha = 0.7) +         # 设置透明度
  geom_density(color = "red",           # 添加密度曲线
               size = 1) +
  labs(x = "BLUP", y = "Count") +
  theme_bw()

# mulin----------------------------------------------------------------------------------
ML_unique_sorted <- sort(unique(mulin$Clone))
MLClone_df <- data.frame(SortedUniqueValues = ML_unique_sorted)
export(MLClone_df, "MLClone.xlsx")

head(mulin)
mod_W_2 <- lmer(length ~ (1|Clone) + Numb, data = mulin)
summary(mod_W_2)

# 提取方差分量
vc <- VarCorr(mod_W_2)
print(vc)
sigma_g <- vc$Clone[[1]]  # Clone的方差
sigma_e <- attr(vc, "sc")^2       # 残差方差

# 计算遗传力
H2 <- sigma_g / (sigma_g + sigma_e)

sigma_g
sigma_e
H2


blup_clone <- ranef(mod_W_2)$Clone
head(blup_clone)
blup_clone$Trait <- "Diameter"
names(blup_clone) <- c("BLUP", "Trait")


head(blup_clone)
export(blup_clone, "ML_Diameter.xlsx")




